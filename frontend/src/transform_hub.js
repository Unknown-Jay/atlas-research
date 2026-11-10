// Atlas v0.30.9 — server-installed transform manifests and reviewed execution.
// This interface never accepts executable code, arbitrary endpoints, or API keys.
const hubOverlay=document.createElement('div');
hubOverlay.id='atlasTransformHub';
hubOverlay.className='atlas-transform-hub-backdrop';
hubOverlay.hidden=true;
hubOverlay.innerHTML=`<section class="atlas-transform-hub-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasHubHeading">
 <header class="atlas-transform-hub-head"><div><span class="atlas-transform-hub-eyebrow">ATLAS / INTELLIGENCE ENGINE</span><h2 id="atlasHubHeading">Transform Hub</h2></div><button type="button" id="atlasHubClose" aria-label="Close Transform Hub">×</button></header>
 <p class="fineprint">Browse all installed transforms, including those with no matching saved entities. Select a category and a transform, then choose a compatible investigation data point. Findings require explicit analyst review.</p>
 <label class="formlabel" for="atlasHubCategory">Use-case category</label>
 <select class="input" id="atlasHubCategory"></select>
 <label class="formlabel" for="atlasHubFilter">Find any installed transform</label>
 <input class="input" id="atlasHubFilter" placeholder="Search tools, providers, or capabilities…" maxlength="100" autocomplete="off" />
 <div id="atlasHubAvailable" class="atlas-transform-hub-list" aria-live="polite"></div>
 <div id="atlasHubChoice" class="atlas-transform-hub-choice" hidden>
  <div id="atlasHubDetails" class="fineprint"></div>
  <p id="atlasHubDiagnostics" class="fineprint" aria-live="polite"></p>
  <button type="button" class="button quiet" id="atlasHubRefreshDiagnostics">Refresh diagnostics</button>
  <label class="formlabel" for="atlasHubNode">Compatible investigation data points</label>
  <select class="input" id="atlasHubNode"></select>
  <p id="atlasHubMatches" class="fineprint"></p>
  <label id="atlasHubPaidRow" class="atlas-transform-hub-paid" hidden><input type="checkbox" id="atlasHubPaid" /> I explicitly authorize a credit-using lookup. The Atlas owner must also enable billable lookups.</label>
 </div>
 <p id="atlasHubStatus" class="atlas-transform-hub-status" role="status" aria-live="polite"></p>
 <footer class="formactions"><button type="button" class="button quiet" id="atlasHubCancel">Close</button><button type="button" class="button primary" id="atlasHubRun" disabled>Review public findings</button></footer>
</section>`;
document.body.append(hubOverlay);
const hubNode=$('atlasHubNode'),hubFilter=$('atlasHubFilter'),hubList=$('atlasHubAvailable'),hubCategory=$('atlasHubCategory');
const hubStatus=$('atlasHubStatus'),hubRun=$('atlasHubRun'),hubChoice=$('atlasHubChoice');
const hubPaid=$('atlasHubPaid'),hubPaidRow=$('atlasHubPaidRow');
let hubManifests=[],hubSelectedId=null,hubBusy=false,hubEpoch=0,hubPreferredNode=null,hubApplicability={},hubUsage={},hubOutcomes={};
function hubMessage(message){hubStatus.textContent=message||''}
function hubClose(){hubOverlay.hidden=true;hubEpoch++;hubBusy=false;hubRun.disabled=true}
$('atlasHubClose').onclick=hubClose;$('atlasHubCancel').onclick=hubClose;
hubOverlay.addEventListener('pointerdown',ev=>{if(ev.target===hubOverlay)hubClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!hubOverlay.hidden){hubClose();ev.stopImmediatePropagation()}},true);
function hubSelectedNode(){return project.nodes.find(n=>n.id===hubNode.value)}
function hubEligible(spec){return hubApplicability[spec?.id]||{readyNodes:[],reviewNodes:[],readyCount:0,reviewCount:0,runnableCount:0,invalidCount:0}}
function hubSelectableNodes(spec){
 const data=hubEligible(spec);
 // A user must explicitly select review-required inputs; never include these
 // in readyCount or runnableCount.
 return [...data.readyNodes,...data.reviewNodes.filter(n=>n.type==='Place'&&[
  'ucdp_one_sided_violence','ucdp_ged_country_events',
  'acled_violence_against_civilians','acled_country_events',
  'gtd_licensed_historical_archive','worldbank_structural_indicators',
  'hdx_humanitarian_needs','unhcr_refugee_population'
 ].includes(spec?.id))];
}
function hubQuota(spec){return (hubUsage.providers||[]).find(row=>row.provider===spec?.provider)}
function hubBlocked(spec){return hubUsage.unavailable||hubQuota(spec)?.blocked}
function hubDiagnosticText(spec){
 const quota=hubQuota(spec),recent=hubOutcomes[spec.id];
 const readiness=!spec.enabled?'Disabled by administrator':!spec.configured?'Credentials required':
  spec.available?'Configured for lookup':spec.unavailableReason;
 const usage=hubUsage.unavailable?'Atlas quota status unavailable':
  !hubUsage.enabled?'Atlas usage accounting off':!quota?'Atlas quota status unknown':
  quota.limit===null?`${quota.attempts} Atlas attempts today · no cap set`:
  `${quota.attempts} / ${quota.limit} Atlas attempts · ${quota.blocked?'daily cap reached':'cap available'} · ${hubUsage.dayUtc} UTC`;
 const outcomeLabels={
  completed:'Lookup completed',
  atlas_quota_exhausted:'Atlas daily cap reached',
  atlas_accounting_unavailable:'Atlas usage accounting unavailable',
  provider_rate_limited:'Provider rate-limited the request',
  provider_timeout:'Provider lookup timed out',
  provider_error:'Provider lookup or response failed'
 };
 const last=recent?`${outcomeLabels[recent.outcome]||'Unknown outcome'} · ${recent.at}`:'No recorded outcome in the recent investigation history';
 return `Configuration: ${readiness}. Quota: ${usage}. Last observed lookup: ${last}.`;
}
function hubUpdateRun(){
 const spec=hubManifests.find(m=>m.id===hubSelectedId);
 hubRun.disabled=hubBusy||!spec||!spec.available||hubBlocked(spec)||!hubSelectableNodes(spec).some(n=>n.id===hubNode.value)||(spec.cost==='billable'&&!hubPaid.checked);
}
function hubRenderMatches(){
 const spec=hubManifests.find(m=>m.id===hubSelectedId);
 hubNode.replaceChildren();hubChoice.hidden=!spec;
 if(!spec){hubUpdateRun();return}
 const eligibility=hubEligible(spec),matches=hubSelectableNodes(spec);
 for(const node of matches){
  const reviewed=eligibility.reviewNodes.some(n=>n.id===node.id);
  hubNode.add(new Option(`${node.label} · ${node.type}${reviewed?' · Verify country identity':''}`,node.id));
 }
 if(hubPreferredNode&&matches.some(n=>n.id===hubPreferredNode))hubNode.value=hubPreferredNode;
 $('atlasHubMatches').textContent=`${eligibility.readyCount} format-validated input(s), ${eligibility.reviewCount} need verification, ${eligibility.invalidCount} rejected by input checks. ${eligibility.unavailableReason||''} Input validation does not guarantee provider results.`;
 if(eligibility.reviewNodes.length){
  const preview=eligibility.reviewNodes.slice(0,3).map(n=>`${n.label}: ${n.reason}`).join(' | ');
  $('atlasHubMatches').textContent+=' Needs review: '+preview;
 }
 if(eligibility.invalidExamples?.length){
  const rejected=eligibility.invalidExamples.slice(0,3).map(n=>`${n.label}: ${n.reason}`).join(' | ');
  $('atlasHubMatches').textContent+=' Rejected examples: '+rejected;
 }
 $('atlasHubDetails').textContent=`${spec.provider} · inputs: ${spec.inputTypes.join(', ')} · outputs: ${spec.outputTypes.join(', ')} · ${spec.description}`;
 $('atlasHubDiagnostics').textContent=hubDiagnosticText(spec);
 hubPaidRow.hidden=!['billable','optional-paid'].includes(spec.cost);
 hubPaid.checked=false;
 hubUpdateRun();
}
function hubRender(){
 const filter=hubFilter.value.trim().toLowerCase(),category=hubCategory.value;
 hubList.replaceChildren();
 const options=hubManifests.filter(m=>(!category||(m.categories||[]).includes(category))&&
   (m.name+' '+m.provider+' '+m.description+' '+m.id).toLowerCase().includes(filter));
 if(!options.length)hubList.append(make('p','fineprint','No installed transforms match this search or category.'));
 for(const spec of options){
  const button=make('button','atlas-transform-hub-item');button.type='button';
  const description=make('span','atlas-transform-hub-item-body');
  description.append(make('strong','',spec.name),make('small','',spec.description));
  const eligible=hubEligible(spec);
  const blocked=hubBlocked(spec);
  const readiness=hubUsage.unavailable?'Quota status unavailable':hubQuota(spec)?.blocked?'Atlas quota exhausted':
   spec.available?'Provider configured':(spec.unavailableReason||'Provider unavailable');
  const chip=make('span','atlas-transform-hub-cost',`${eligible.readyCount} valid · ${eligible.reviewCount} review · ${blocked?0:eligible.runnableCount} runnable · ${readiness}`);
  button.append(description,chip);
  button.classList.toggle('chosen',hubSelectedId===spec.id);
  // Unavailable transforms must remain selectable for discovery.
  button.onclick=()=>{hubSelectedId=spec.id;hubRender();hubRenderMatches();hubMessage(spec.available?'Choose a compatible entity to run this transform.':(spec.unavailableReason||'Provider unavailable'))};
  hubList.append(button);
 }
 if(!hubManifests.some(m=>m.id===hubSelectedId)){hubSelectedId=null;hubChoice.hidden=true}
 hubUpdateRun();
}
hubPaid.onchange=hubUpdateRun;hubNode.onchange=()=>{hubPreferredNode=hubNode.value;hubUpdateRun()};
hubFilter.oninput=hubRender;hubCategory.onchange=hubRender;
async function hubOpen(entityId=null,transformId=null){
 if(!activeProjectId||!serverReady){toast('Open a saved investigation first');return}
 const epoch=++hubEpoch,pid=activeProjectId;
 hubOverlay.hidden=false;hubFilter.value='';hubPaid.checked=false;hubSelectedId=null;
 hubPreferredNode=entityId||(selected?.kind==='node'?selected.id:null);
 hubMessage('Loading server-installed transform catalogue…');
 hubCategory.replaceChildren();hubCategory.add(new Option('All use cases',''));
 hubNode.replaceChildren();hubList.replaceChildren();hubChoice.hidden=true;hubRun.disabled=true;hubApplicability={};hubUsage={};hubOutcomes={};
 try{
  const response=await api('/api/transforms/hub');
  const applicability=await api(`/api/projects/${encodeURIComponent(pid)}/transforms/hub/applicability`);
  if(epoch!==hubEpoch||hubOverlay.hidden||pid!==activeProjectId)return;
  hubManifests=response.transforms||[];
  hubUsage=response.usage||{};
  hubOutcomes=applicability.recentOutcomes||{};
  if(applicability.projectVersion!==serverVersion){hubMessage('Investigation changed. Reload the saved investigation and reopen the catalogue.');return}
  hubApplicability=applicability.transforms||{};
  for(const category of response.categories||[])hubCategory.add(new Option(category.name,category.id));
  const followUp=hubManifests.find(item=>item.id===transformId);
  if(followUp&&hubEligible(followUp).readyNodes.some(item=>item.id===entityId))hubSelectedId=transformId;
  hubMessage(hubSelectedId?'Review the selected follow-up before running it.':
   transformId?'The saved finding no longer qualifies for the suggested follow-up.':
   `${hubManifests.length} installed transforms. Counts validate input formats, not the existence of provider results.`);
  hubRender();
  if(hubSelectedId)hubRenderMatches();
 }catch(err){if(epoch===hubEpoch)hubMessage('Unable to load transform catalogue: '+err.message)}
}
$('atlasHubRefreshDiagnostics').onclick=async()=>{
 if(hubBusy||!activeProjectId)return;
 const pid=activeProjectId,epoch=++hubEpoch;
 hubBusy=true;hubUpdateRun();
 try{
  const [catalog,applicability]=await Promise.all([
   api('/api/transforms/hub'),
   api(`/api/projects/${encodeURIComponent(pid)}/transforms/hub/applicability`)
  ]);
  if(epoch!==hubEpoch||hubOverlay.hidden||pid!==activeProjectId)return;
  if(applicability.projectVersion!==serverVersion){hubMessage('Investigation changed. Reopen Transform Hub.');return}
  hubManifests=catalog.transforms||[];hubUsage=catalog.usage||{};
  hubApplicability=applicability.transforms||{};hubOutcomes=applicability.recentOutcomes||{};
  hubRender();hubRenderMatches();hubMessage('Diagnostics refreshed without contacting providers.');
 }catch(err){if(epoch===hubEpoch)hubMessage('Unable to refresh diagnostics: '+err.message)}
 finally{if(epoch===hubEpoch){hubBusy=false;hubUpdateRun()}}
};
hubRun.onclick=async()=>{
 const manifest=hubManifests.find(m=>m.id===hubSelectedId),node=hubSelectedNode();
 if(hubBusy||!manifest||!node||!manifest.available||hubBlocked(manifest)||!activeProjectId||!hubSelectableNodes(manifest).some(n=>n.id===node.id))return;
 if(manifest.cost==='billable'&&!hubPaid.checked){hubMessage('Confirm the credit-using lookup first.');return}
 const reviewNode=hubEligible(manifest).reviewNodes.find(n=>n.id===node.id);
 if(reviewNode&&!window.confirm(`This country identity has not been validated for ${manifest.provider}. ${reviewNode.reason} Continue with an explicit provider lookup for ${node.label}?`))return;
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
  transformState={provider:result.provider,nodeId:entityId,rows:[],kind:'transform-hub',transformId:manifest.id,sourceResult:result,
   requireSelection:!!result.followUpPreviews?.length||
    ['gleif_corporate_structure','opensanctions_company_screen','opensanctions_designation_history'].includes(manifest.id)};
  showTransform('Transform Hub · '+manifest.name,
   `Read-only result captured ${result.checkedAt}. Review source citations and individual findings before importing anything.`);
  showTransformRows(result.findings||[],result.notice||'Provider results are candidate leads, not attribution.');
  if(result.followUpPreviews?.length)hubAttachFollowUps(transformState);
  if(['bitcoin_address_snapshot','bitcoin_transaction_detail','ethereum_address_snapshot'].includes(manifest.id))hubAttachBlockchainReview();
 }catch(err){if(epoch===hubEpoch)hubMessage('Lookup was not completed: '+err.message)}
 finally{if(epoch===hubEpoch){hubBusy=false;hubPaid.onchange()}}
};
function hubFollowUpNode(state,row){
 const node=project.nodes.find(item=>item.type===row.type&&item.label===row.label&&item.externalId===row.externalId);
 if(!node)return null;
 return project.edges.some(edge=>edge.source===state.nodeId&&edge.target===node.id&&
  edge.label===row.relation&&edge.url===row.sourceUrl&&edge.citation===row.citation)?node:null;
}
function hubFollowUpPanel(state,previews,saved){
 const panel=make('section','atlas-blockchain-handoff');
 panel.append(make('strong','','Suggested follow-ups'),make('p','fineprint',saved?
  'Open a follow-up to review its current availability. Run it separately when you are ready.':
  'Review and import a finding to unlock its follow-up. Importing does not run a lookup.'));
 for(const preview of previews){
  const row=state.rows[preview.findingIndex];
  const entry=make('div','atlas-transform-evidence');
  entry.append(make('strong','',preview.name+' · '+row.label+' · '+row.externalId));
  const cost=preview.cost==='billable'?'Credit-using lookup':'Public lookup';
  entry.append(make('p','fineprint',`${preview.reason} ${cost} via ${preview.provider} · up to ${preview.maxRequests} provider request(s). No graph changes during lookup.`));
  entry.append(make('small','',`Based on: ${row.citation}`));
  if(saved){
   const button=make('button','button quiet','Open follow-up in Transform Hub');
   button.type='button';
   button.onclick=async()=>{
    const review=transformState,pid=state.projectId;
    if(pid!==activeProjectId)return;
    button.disabled=true;
    try{
     await settleWrites();
     if(transformState!==review||pid!==activeProjectId)return;
     const node=hubFollowUpNode(state,row);
     if(!node){toast('The reviewed finding has changed. Reopen Transform Hub from a saved entity.');return}
     closeTransform();
     void hubOpen(node.id,preview.transformId);
    }catch(err){toast('Unable to confirm the saved finding: '+err.message)}
    finally{button.disabled=false}
   };
   entry.append(button);
  }
  panel.append(entry);
 }
 return panel;
}
function hubAttachFollowUps(state){
 const previews=state.sourceResult.followUpPreviews.filter(preview=>state.rows[preview.findingIndex]);
 if(!previews.length)return;
 $('transformBody').append(hubFollowUpPanel(state,previews,false));
 state.afterImport=chosen=>{
  const saved=previews.filter(preview=>{
   const row=state.rows[preview.findingIndex];
   return chosen.includes(row)&&hubFollowUpNode(state,row);
  });
  if(!saved.length)return;
  transformState={rows:[]};
  showTransform('Reviewed follow-up preview','The selected findings are now in the investigation graph.');
  $('transformBody').append(hubFollowUpPanel(state,saved,true));
 };
}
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

// v0.36.5 — optional explicit, read-only handoff before existing analyst import.
function hubAttachBlockchainReview(){
 const state=transformState;if(!state||!state.sourceResult)return;
 const root=$('transformBody'),holder=make('section','atlas-blockchain-handoff');
 const title=make('strong','','Blockchain evidence acknowledgement');
 const note=make('p','fineprint','Select up to 12 findings above and acknowledge each selected source. This prepares an unverified review packet; it does not submit an approval or modify the graph.');
 const acks=make('div','atlas-blockchain-acks');
 const button=make('button','button quiet','Prepare acknowledged review packet');button.type='button';
 const message=make('p','fineprint','');
 const refresh=()=>{
  acks.replaceChildren();
  const boxes=[...root.querySelectorAll('.transformitem input[type=checkbox]:checked')];
  for(const box of boxes.slice(0,12)){
   const row=state.rows[Number(box.dataset.row)];if(!row)continue;
   const label=make('label','atlas-blockchain-ack'),check=document.createElement('input');
   check.type='checkbox';check.dataset.evidenceId=row.externalId||'';
   label.append(check,make('span','',`I inspected the source for ${row.label}`));acks.append(label);
  }
  button.disabled=boxes.length===0||boxes.length>12||boxes.some(b=>!state.rows[Number(b.dataset.row)]?.externalId);
  message.textContent=boxes.length>12?'Select no more than 12 blockchain findings.':'';
 };
 for(const box of root.querySelectorAll('.transformitem input[type=checkbox]'))box.addEventListener('change',refresh);
 button.onclick=async()=>{
  const current=transformState;
  if(current!==state||!activeProjectId||!state.nodeId)return;
  const selected=[...root.querySelectorAll('.transformitem input[type=checkbox]:checked')].map(b=>state.rows[Number(b.dataset.row)]?.externalId);
  const acknowledged=[...acks.querySelectorAll('input:checked')].map(b=>b.dataset.evidenceId);
  if(!selected.length||selected.length>12||selected.some(v=>!v)||acknowledged.length!==selected.length){message.textContent='Explicitly acknowledge every selected finding.';return}
  const pid=activeProjectId;button.disabled=true;message.textContent='Preparing read-only handoff…';
  try{
   await settleWrites();
   if(transformState!==state||activeProjectId!==pid)return;
   const response=await api(`/api/projects/${encodeURIComponent(pid)}/transforms/blockchain/review-handoff`,{
    method:'POST',body:JSON.stringify({transformId:state.transformId,nodeId:state.nodeId,
     projectVersion:serverVersion,result:state.sourceResult,selectedIds:selected,acknowledgedIds:acknowledged})});
   if(transformState!==state||activeProjectId!==pid)return;
   message.textContent=`Handoff prepared · SHA-256 ${response.sha256}. No graph changes. Review the selected findings and use existing analyst import controls only if you decide to import.`;
   const copy=make('button','button quiet','Copy review packet JSON');copy.type='button';
   copy.onclick=()=>navigator.clipboard?.writeText(JSON.stringify(response,null,2)).then(()=>toast('Review packet copied')).catch(()=>toast('Clipboard unavailable'));
   holder.querySelector('.atlas-blockchain-copy')?.remove();
   const wrap=make('div','atlas-blockchain-copy');wrap.append(copy);holder.append(wrap);
  }catch(err){message.textContent='Review packet not prepared: '+err.message}
  finally{button.disabled=false}
 };
 holder.append(title,note,acks,button,message);root.append(holder);refresh();
}
