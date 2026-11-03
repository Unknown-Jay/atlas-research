// Atlas v0.16: bounded background transform chains with explicit analyst approval.
const wfOverlay=document.createElement('div');wfOverlay.className='atlas-workflow-backdrop';wfOverlay.hidden=true;
wfOverlay.innerHTML=`<section class="atlas-workflow-dialog" role="dialog" aria-modal="true" aria-labelledby="wfTitle">
 <header class="atlas-wf-head"><div><div class="atlas-wf-eyebrow">ATLAS / RESEARCH AUTOMATION</div><h2 id="wfTitle">Workflow Engine</h2><p>Run bounded passive transforms. No findings enter your graph until you approve them.</p></div><button type="button" class="atlas-wf-close" id="wfClose" aria-label="Close workflows">✕</button></header>
 <div class="atlas-wf-body"><section class="atlas-wf-panel"><label class="atlas-wf-label" for="wfTemplate">Workflow template</label><select class="atlas-wf-select" id="wfTemplate"></select><p id="wfDescription" class="atlas-wf-description"></p>
 <label class="atlas-wf-label">Source entities · maximum 4</label><div class="atlas-wf-entities" id="wfEntities"></div>
 <label class="atlas-wf-label" for="wfRetries">Transient failure retries</label><select class="atlas-wf-select" id="wfRetries"><option value="0">None</option><option value="1" selected>1 retry</option><option value="2">2 retries</option></select>
 <div class="atlas-wf-actions"><button class="atlas-wf-btn primary" id="wfStart">Run workflow</button><button class="atlas-wf-btn" id="wfRefresh">Refresh</button></div><p id="wfNotice" class="atlas-wf-status" role="status"></p><label class="atlas-wf-label">Recent runs</label><div id="wfHistory" class="atlas-wf-history"></div>
 </section><section class="atlas-wf-panel"><div id="wfDetail" class="atlas-wf-details"><p class="atlas-wf-notice">Select a workflow run to inspect results and approve individual findings.</p></div></section></div>
 <footer class="atlas-wf-footer"><span>Authenticated · Rate-limited · Source-linked</span><span>Existing saved entities only · Max 4 subjects</span></footer></section>`;
document.body.append(wfOverlay);
const wfEl=id=>document.getElementById(id);
const wfElement=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=String(text);return el};
const wfButton=(text,func,variant='')=>{const el=wfElement('button','atlas-wf-btn '+variant,text);el.type='button';el.onclick=func;return el};
let wfCatalog=[],wfRunId=null,wfProjectId=null,wfTimer=null,wfCurrentStatus=null;
const wfNote=text=>{wfEl('wfNotice').textContent=String(text||'')};
const wfPath=(suffix='')=>`/api/projects/${encodeURIComponent(activeProjectId)}/workflows${suffix}`;
function wfClose(){wfOverlay.hidden=true;if(wfTimer){clearInterval(wfTimer);wfTimer=null}}
wfEl('wfClose').onclick=wfClose;
wfOverlay.addEventListener('pointerdown',ev=>{if(ev.target===wfOverlay)wfClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!wfOverlay.hidden){wfClose();ev.stopImmediatePropagation()}},true);
function wfSelectNodes(){
 const template=wfCatalog.find(t=>t.id===wfEl('wfTemplate').value);if(!template)return;
 wfEl('wfDescription').textContent=template.description+' Steps: '+template.steps.join(' → ');
 const root=wfEl('wfEntities');root.replaceChildren();
 const matches=project.nodes.filter(n=>n.type===template.entityType);
 if(!matches.length){root.append(wfElement('p','atlas-wf-notice','No '+template.entityType+' entities in this investigation.'));return}
 for(const node of matches.slice(0,200)){
  const row=wfElement('label','atlas-wf-entity'),c=document.createElement('input');c.type='checkbox';c.value=node.id;
  c.checked=opsSelected.has(node.id) || selected?.id===node.id;
  c.onchange=()=>{if(root.querySelectorAll('input:checked').length>4){c.checked=false;wfNote('Maximum 4 entities per run.')}};
  row.append(c,wfElement('span','',node.label+' · '+node.id.slice(0,8)));root.append(row);
 }
}
function wfRenderHistory(rows){
 const root=wfEl('wfHistory');root.replaceChildren();
 if(!rows.length){root.append(wfElement('p','atlas-wf-notice','No workflow runs yet.'));return}
 for(const row of rows){
  const b=wfElement('button',row.id===wfRunId?'active':'');const name=wfCatalog.find(t=>t.id===row.template)?.label||row.template;
  b.append(wfElement('span','',name+' · '+row.inputs.length+' subject(s)'),wfElement('small','',row.status.replace('_',' ')));
  b.onclick=()=>{wfRunId=row.id;void wfRefresh()};root.append(b);
 }
}
async function wfRefresh(){
 if(wfOverlay.hidden||!activeProjectId)return;
 try{
  const runs=await api(wfPath());wfRenderHistory(runs);
  if(!wfRunId&&runs.length)wfRunId=runs[0].id;
  if(wfRunId){const detail=await api(wfPath('/'+encodeURIComponent(wfRunId)));wfRenderDetail(detail)}
 }catch(err){wfNote('Workflow API: '+err.message)}
}
function wfRenderDetail(run){
 wfCurrentStatus=run.status;
 const root=wfEl('wfDetail');root.replaceChildren();
 const heading=wfElement('div','atlas-wf-metrics');
 for(const [key,value] of [['State',run.status],['Steps',`${run.stepCount}/${run.totalSteps}`],['Findings',run.findingCount],['Imported',run.approvedCount]]){
  const span=wfElement('span');span.append(wfElement('b','',value),wfElement('span','', ' · '+key));heading.append(span);
 }root.append(heading);
 if(['queued','running'].includes(run.status))root.append(wfButton(run.cancelRequested?'Cancelling…':'Cancel run',async()=>{
  try{await api(wfPath('/'+encodeURIComponent(run.id)+'/cancel'),{method:'POST'});wfNote('Cancellation requested.');await wfRefresh()}catch(e){wfNote(e.message)}
 }));
 if(['failed','cancelled','interrupted'].includes(run.status))root.append(wfButton('Retry as a new run',async()=>{
  try{const next=await api(wfPath('/'+encodeURIComponent(run.id)+'/retry'),{method:'POST'});wfRunId=next.id;wfNote('New run started.');await wfRefresh()}catch(e){wfNote(e.message)}
 }));
 const steps=wfElement('div','atlas-wf-steps');
 for(const entry of run.steps){const line=wfElement('div','atlas-wf-step');line.append(wfElement('span','',entry.provider+' · '+entry.subject),wfElement('small','',entry.status+' · '+entry.attempts+' attempt(s)'));steps.append(line)}
 root.append(wfElement('label','atlas-wf-label','Execution steps'),steps);
 for(const err of run.errors)root.append(wfElement('p','atlas-wf-notice',`${err.step} · ${err.message}`));
 if(run.status==='awaiting_review'){
  root.append(wfElement('label','atlas-wf-label','Select findings for graph import (unchecked by default)'));
  const findings=wfElement('div','atlas-wf-findings');
  for(const [i,f] of run.findings.entries()){
   const row=wfElement('label','atlas-wf-finding'),check=document.createElement('input');check.type='checkbox';check.value=String(i);
   const body=wfElement('div');body.append(wfElement('strong','',f.relation+' → '+f.label),wfElement('span','',`${f.provider} · ${f.citation}`));
   if(f.sourceUrl)body.append(wfElement('span','',f.sourceUrl));row.append(check,body);findings.append(row);
  }root.append(findings);
  const actions=wfElement('div','atlas-wf-actions');
  actions.append(wfButton('Import approved findings',async()=>{
   const indices=[...findings.querySelectorAll('input:checked')].map(x=>Number(x.value));
   if(!indices.length){wfNote('Select at least one finding, or dismiss the run.');return}
   await wfApprove(run.id,indices);
  },'primary'),wfButton('Dismiss findings',()=>wfApprove(run.id,[])));
  root.append(actions);
  root.append(wfElement('p','atlas-wf-notice','These are source observations. Shared identifiers, hosting, or usernames do not prove common ownership, account control or identity.'));
 }else if(run.findings.length){root.append(wfElement('p','atlas-wf-notice',`${run.findings.length} staged findings. Review is available only when the run is awaiting approval.`))}
 if(!run.findings.length&&run.status==='completed')root.append(wfElement('p','atlas-wf-notice','No supported public findings. The graph was not changed.'));
}
async function wfApprove(id,indices){
 try{
  await settleWrites();
  const result=await api(wfPath('/'+encodeURIComponent(id)+'/approve'),{method:'POST',body:JSON.stringify({indices,projectVersion:serverVersion})});
  wfNote(`Review completed · ${result.imported} relationship(s) imported.`);
  await activateServerProject(activeProjectId);
  await wfRefresh();
 }catch(error){wfNote('Approval failed: '+error.message+' · Reload the latest project before retrying.')}
}
async function wfStart(){
 try{
  await settleWrites();
  const ids=[...wfEl('wfEntities').querySelectorAll('input:checked')].map(el=>el.value);
  if(!ids.length){wfNote('Choose at least one source entity.');return}
  const row=await api(wfPath(),{method:'POST',body:JSON.stringify({template:wfEl('wfTemplate').value,entityIds:ids,maxRetries:Number(wfEl('wfRetries').value)})});
  wfRunId=row.id;wfNote('Workflow queued. Results will require approval.');await wfRefresh();
 }catch(err){wfNote('Unable to start workflow: '+err.message)}
}
wfEl('wfStart').onclick=wfStart;wfEl('wfRefresh').onclick=()=>void wfRefresh();wfEl('wfTemplate').onchange=wfSelectNodes;
async function wfOpen(){
 if(!activeProjectId){toast('Open an investigation first');return}
 wfOverlay.hidden=false;
 if(wfProjectId!==activeProjectId){wfProjectId=activeProjectId;wfRunId=null}
 try{wfCatalog=await api('/api/workflows/catalog');wfEl('wfTemplate').replaceChildren();
  for(const row of wfCatalog){const option=document.createElement('option');option.value=row.id;option.textContent=row.label;wfEl('wfTemplate').append(option)}
  const selection=project.nodes.find(n=>opsSelected.has(n.id)||selected?.id===n.id);
  if(selection){const matching=wfCatalog.find(x=>x.entityType===selection.type);if(matching)wfEl('wfTemplate').value=matching.id}
  wfSelectNodes();await wfRefresh();
  if(wfTimer)clearInterval(wfTimer);
  wfTimer=setInterval(()=>{if(!wfOverlay.hidden&&['queued','running'].includes(wfCurrentStatus))void wfRefresh()},2500);
 }catch(err){wfNote('Unable to load workflows: '+err.message)}
}
// Dedicated menu and console commands; no Bash/Zsh execution.
opsMenu('Workflows', [['Open workflow engine',()=>void wfOpen(),''],['Recent workflow runs',()=>void wfOpen(),'']]);
const wfConsoleOriginal=opsExecute;
opsExecute=async function(raw){
 const args=opsTokens(String(raw||'').trim());
 if((args[0]||'').toLowerCase()!=='workflow')return wfConsoleOriginal(raw);
 opsPrint('atlas > '+raw,'prompt');
 const sub=(args[1]||'open').toLowerCase();
 if(sub==='open'||sub==='list'){await wfOpen();opsPrint('Workflow engine opened');return}
 if(sub==='run'){
  await wfOpen();const name=(args[2]||'').toLowerCase();
  if(name){const option=[...wfEl('wfTemplate').options].find(o=>o.value===name);if(!option)return opsPrint('Unknown workflow template. Type workflow list.','error');wfEl('wfTemplate').value=name;wfSelectNodes()}
  opsPrint('Choose source entities and confirm Run workflow in the panel.');return;
 }
 return opsPrint('Usage: workflow open | list | run <template>','error');
};
opsCompletions.push('workflow open','workflow list','workflow run domain-footprint','workflow run username-profiles','workflow run email-infrastructure','workflow run phone-metadata');
const wfAction=wfButton('Workflows',()=>void wfOpen());wfAction.title='Open bounded passive research workflow engine';opsControls.append(wfAction);
