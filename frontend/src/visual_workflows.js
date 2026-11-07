// Atlas v0.31.0 — project-scoped visual investigation workflow builder.
// A bounded DAG of preinstalled transforms; no scripts, external endpoints or automatic graph writes.
const flowOverlay=document.createElement('div');
flowOverlay.className='atlas-flow-backdrop';flowOverlay.id='atlasVisualWorkflow';flowOverlay.hidden=true;
flowOverlay.innerHTML=`<section class="atlas-flow-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasFlowHeading">
 <header class="atlas-flow-header"><div><span class="atlas-flow-eyebrow">ATLAS / INVESTIGATION AUTOMATION</span><h2 id="atlasFlowHeading">Visual Workflow Builder</h2></div><button type="button" id="atlasFlowClose" aria-label="Close Workflow Builder">×</button></header>
 <p class="fineprint">Design reusable, evidence-first research chains from installed Transform Hub adapters. Results are read-only until an analyst explicitly imports eligible findings. No arbitrary scripts or paid transforms.</p>
 <div class="atlas-flow-toolbar"><label>Saved workflows<select class="input" id="atlasFlowSaved"></select></label><button class="button quiet" type="button" id="atlasFlowNew">New workflow</button><label>Starting entity<select class="input" id="atlasFlowSeed"></select></label></div>
 <label class="formlabel" for="atlasFlowName">Workflow name</label><input class="input" id="atlasFlowName" maxlength="100" placeholder="e.g. Domain infrastructure review" />
 <div class="atlas-flow-section-head"><strong>Research stages</strong><button class="button quiet" type="button" id="atlasFlowAdd">+ Add stage</button></div>
 <div id="atlasFlowCanvas" class="atlas-flow-canvas" aria-label="Connected workflow stages"></div>
 <p id="atlasFlowMessage" class="atlas-flow-message" role="status" aria-live="polite"></p>
 <footer class="atlas-flow-buttons"><button class="button quiet" type="button" id="atlasFlowPreview">Validate plan</button><button class="button quiet" type="button" id="atlasFlowSave">Save workflow</button><button class="button primary" type="button" id="atlasFlowExecute">Run research</button></footer>
 <div class="atlas-flow-section-head"><strong>Execution history</strong><button class="button quiet" type="button" id="atlasFlowRefreshRuns">Refresh</button></div>
 <div id="atlasFlowRuns" class="atlas-flow-runs"></div>
 <div id="atlasFlowResults" class="atlas-flow-results" aria-live="polite"></div>
 <footer class="atlas-flow-buttons"><button class="button quiet" type="button" id="atlasFlowCancel">Close</button></footer>
</section>`;
document.body.append(flowOverlay);
const flowEl=id=>document.getElementById(id);
const flowCanvas=flowEl('atlasFlowCanvas'),flowSeed=flowEl('atlasFlowSeed'),flowSaved=flowEl('atlasFlowSaved');
let flowCatalog=[],flowDefinitions=[],flowCurrent=null,flowSteps=[],flowBusy=false,flowEpoch=0;
function flowMessage(message){flowEl('atlasFlowMessage').textContent=message||''}
function flowDom(tag,klass,text){const el=document.createElement(tag);if(klass)el.className=klass;if(text!==undefined)el.textContent=text;return el}
function flowOption(select,value,label){const option=new Option(label,value);select.add(option);return option}
function flowClose(){flowOverlay.hidden=true;flowEpoch++;flowBusy=false}
flowEl('atlasFlowClose').onclick=flowClose;flowEl('atlasFlowCancel').onclick=flowClose;
flowOverlay.addEventListener('pointerdown',ev=>{if(ev.target===flowOverlay)flowClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!flowOverlay.hidden){flowClose();ev.stopImmediatePropagation()}},true);
function flowSeedNode(){return project.nodes.find(n=>n.id===flowSeed.value)}
function flowSourceTypes(source,index){
 if(source==='seed')return flowSeedNode()?[flowSeedNode().type]:[];
 const upstream=flowSteps.slice(0,index).find(s=>s.id===source);
 return flowCatalog.find(m=>m.id===upstream?.transformId)?.outputTypes||[];
}
function flowOptionsForSource(source,index){const types=flowSourceTypes(source,index);return flowCatalog.filter(m=>m.available&&m.cost!=='billable'&&m.inputTypes.some(t=>types.includes(t)))}
function flowRender(){
 flowCanvas.replaceChildren();const seed=flowSeedNode();
 const seedCard=flowDom('div','atlas-flow-seed',seed?`${seed.label} · ${seed.type}`:'Choose a saved starting entity');
 flowCanvas.append(seedCard);
 for(const [index,step] of flowSteps.entries()){
  const arrow=flowDom('div','atlas-flow-arrow','↓');flowCanvas.append(arrow);
  const card=flowDom('section','atlas-flow-card'),heading=flowDom('div','atlas-flow-stage-heading');
  heading.append(flowDom('strong','',`Stage ${index+1}`),flowDom('small','',step.id));
  const remove=flowDom('button','atlas-flow-remove','Remove');remove.type='button';
  remove.onclick=()=>{const removed=step.id;flowSteps.splice(index,1);
    for(const [i,next] of flowSteps.entries())if(next.source===removed)next.source='seed';
    flowRender()};heading.append(remove);card.append(heading);
  const row=flowDom('div','atlas-flow-stage-fields');
  const sourceLabel=flowDom('label','','Input from');const sourceSelect=flowDom('select','input');
  flowOption(sourceSelect,'seed','Starting entity');
  for(const prior of flowSteps.slice(0,index))flowOption(sourceSelect,prior.id,`Stage ${flowSteps.indexOf(prior)+1}: ${prior.id}`);
  if(![...sourceSelect.options].some(o=>o.value===step.source))step.source='seed';
  sourceSelect.value=step.source;
  sourceSelect.onchange=()=>{step.source=sourceSelect.value;step.transformId='';flowRender()};
  sourceLabel.append(sourceSelect);
  const transformLabel=flowDom('label','','Transform');const transformSelect=flowDom('select','input');
  const available=flowOptionsForSource(step.source,index);
  flowOption(transformSelect,'','Choose installed transform');
  for(const manifest of available)flowOption(transformSelect,manifest.id,`${manifest.name} · ${manifest.cost}`);
  if(!available.some(m=>m.id===step.transformId))step.transformId='';
  transformSelect.value=step.transformId;
  transformSelect.onchange=()=>{step.transformId=transformSelect.value;
    // A downstream selection may no longer be compatible; allow the user to repair it.
    flowRender()};
  transformLabel.append(transformSelect);row.append(sourceLabel,transformLabel);card.append(row);
  const chosen=flowCatalog.find(m=>m.id===step.transformId);
  card.append(flowDom('p','fineprint',chosen?`${chosen.description} · Outputs: ${chosen.outputTypes.join(', ')}`:'Select a compatible transform. Branching is controlled by “Input from”.'));
  flowCanvas.append(card);
 }
 flowEl('atlasFlowAdd').disabled=!seed||flowSteps.length>=4;
 flowEl('atlasFlowExecute').disabled=flowBusy||!flowCurrent||!seed||flowSteps.some(s=>!s.transformId);
 flowEl('atlasFlowSave').disabled=flowBusy||!seed||!flowSteps.length||flowSteps.some(s=>!s.transformId);
}
function flowNew(){flowCurrent=null;flowEl('atlasFlowName').value='';flowSaved.value='';flowSteps=[];
 flowEl('atlasFlowRuns').replaceChildren();flowEl('atlasFlowResults').replaceChildren();flowMessage('New workflow: choose a starting entity, then add stages.');flowRender()}
function flowLoadSaved(){const selected=flowDefinitions.find(x=>x.id===flowSaved.value);
 if(!selected){flowNew();return}
 flowCurrent=selected;flowEl('atlasFlowName').value=selected.name;
 const matching=project.nodes.find(n=>n.type===selected.seedType);
 if(matching)flowSeed.value=matching.id;
 flowSteps=selected.steps.map(s=>({...s}));flowEl('atlasFlowResults').replaceChildren();
 flowMessage(`Loaded version ${selected.version}. Save any edits before running.`);flowRender();void flowLoadRuns()}
async function flowLoadRuns(){const current=flowCurrent,pid=activeProjectId,epoch=flowEpoch;
 flowEl('atlasFlowRuns').replaceChildren();if(!current||!pid)return;
 try{const rows=await api(`/api/projects/${encodeURIComponent(pid)}/visual-workflows/${encodeURIComponent(current.id)}/runs`);
  if(epoch!==flowEpoch||pid!==activeProjectId||flowCurrent?.id!==current.id)return;
  if(!rows.length){flowEl('atlasFlowRuns').append(flowDom('p','fineprint','No saved executions yet.'));return}
  for(const run of rows){const button=flowDom('button','atlas-flow-history',`${run.createdAt.slice(0,19).replace('T',' ')} · ${run.findingCount} findings · ${run.providerCalls} lookups`);
   button.type='button';button.onclick=async()=>{try{const record=await api(`/api/projects/${encodeURIComponent(pid)}/visual-workflows/${encodeURIComponent(current.id)}/runs/${encodeURIComponent(run.id)}`);
    if(epoch===flowEpoch&&pid===activeProjectId)flowShowResult(record)}catch(err){flowMessage(err.message)}};
   flowEl('atlasFlowRuns').append(button)}
 }catch(err){if(epoch===flowEpoch)flowMessage('Unable to load run history: '+err.message)}
}
function flowDefinition(){const seed=flowSeedNode();if(!seed)throw Error('Choose a starting entity');
 const name=flowEl('atlasFlowName').value.trim();if(!name)throw Error('Enter a workflow name');
 if(!flowSteps.length||flowSteps.some(s=>!s.transformId))throw Error('Configure at least one stage');
 return {name,seedType:seed.type,steps:flowSteps.map(s=>({...s}))}}
async function flowCall(action){if(flowBusy||!activeProjectId)return;
 const epoch=flowEpoch,pid=activeProjectId;flowBusy=true;flowRender();
 try{
  await settleWrites();if(pid!==activeProjectId||epoch!==flowEpoch)return;
  const body=flowDefinition();const base=`/api/projects/${encodeURIComponent(pid)}/visual-workflows`;
  if(action==='plan'){
   const plan=await api(base+'/plan',{method:'POST',body:JSON.stringify(body)});
   if(epoch===flowEpoch)flowMessage(`Valid plan · ${plan.steps.length} stages · max ${plan.limits.maxProviderCalls} provider requests · no automatic graph writes.`);
  }else if(action==='save'){
   const url=flowCurrent?`${base}/${encodeURIComponent(flowCurrent.id)}`:base;
   const record=await api(url,{method:flowCurrent?'PUT':'POST',body:JSON.stringify(flowCurrent?{...body,expectedVersion:flowCurrent.version}:body)});
   if(epoch!==flowEpoch)return;
   flowCurrent=record;const pos=flowDefinitions.findIndex(x=>x.id===record.id);
   if(pos>=0)flowDefinitions[pos]=record;else flowDefinitions.unshift(record);
   flowSaved.replaceChildren(flowOptionPlaceholder());
   for(const item of flowDefinitions)flowOption(flowSaved,item.id,item.name);flowSaved.value=record.id;
   flowMessage(`Saved workflow v${record.version}. No provider lookups were made.`);void flowLoadRuns();
  }else if(action==='execute'){
   if(!flowCurrent)throw Error('Save the workflow first');
   // Never execute a silently modified definition. All stages must match the saved version.
   if(body.steps.length!==flowCurrent.steps.length||body.steps.some((step,i)=>step.id!==flowCurrent.steps[i].id||step.source!==flowCurrent.steps[i].source||step.transformId!==flowCurrent.steps[i].transformId)||body.name!==flowCurrent.name||body.seedType!==flowCurrent.seedType)
    throw Error('Save your workflow edits before running');
   const seed=flowSeedNode();flowMessage('Executing bounded read-only research…');
   const result=await api(`${base}/${encodeURIComponent(flowCurrent.id)}/execute`,{method:'POST',body:JSON.stringify({nodeId:seed.id,projectVersion:serverVersion})});
   if(epoch===flowEpoch){flowShowResult(result);flowMessage(`Completed ${result.providerCalls} provider calls. Review ${result.findingCount} findings; graph unchanged.`);void flowLoadRuns()}
  }
 }catch(err){if(epoch===flowEpoch)flowMessage('Workflow '+action+' failed: '+err.message)}
 finally{if(epoch===flowEpoch){flowBusy=false;flowRender()}}
}
function flowOptionPlaceholder(){return new Option('Choose a saved workflow','')}
function flowShowResult(result){
 const target=flowEl('atlasFlowResults');target.replaceChildren();
 target.append(flowDom('h3','','Execution evidence'));
 target.append(flowDom('p','fineprint',`${result.findingCount} findings · ${result.providerCalls} provider calls. ${result.notice||'No graph writes.'}`));
 const direct=[];
 for(const stage of result.stages||[]){
  const card=flowDom('section','atlas-flow-result-stage');card.append(flowDom('strong','',`${stage.id} · ${stage.transformId} · ${stage.status}`));
  card.append(flowDom('p','fineprint',`${stage.inputCount} input(s) · ${stage.findingCount} findings`));
  for(const finding of stage.findings||[]){
   const item=flowDom('div','atlas-flow-result-item');
   item.append(flowDom('strong','',`${finding.type}: ${finding.label}`));
   item.append(flowDom('small','',`${finding.parentType}: ${finding.parentLabel} → ${finding.relation} · ${finding.citation||'No source citation'}`));
   if(finding.sourceUrl&&validHttpUrl(finding.sourceUrl)){const link=flowDom('a','','Source evidence');link.href=finding.sourceUrl;link.rel='noopener noreferrer';link.target='_blank';item.append(link)}
   card.append(item);
   if(finding.parentStep==='seed'&&finding.parentNodeId===result.seedId)direct.push(finding);
  }
  target.append(card)
 }
 const buttons=flowDom('div','atlas-flow-buttons'),download=flowDom('button','button quiet','Export evidence JSON');download.type='button';
 download.onclick=()=>{const blob=new Blob([JSON.stringify(result,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);
  const anchor=document.createElement('a');anchor.href=url;anchor.download='atlas-visual-workflow-evidence.json';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
 buttons.append(download);
 if(direct.length){const review=flowDom('button','button primary',`Review ${direct.length} direct finding(s)`);review.type='button';
  review.onclick=()=>{if((result.projectVersion!==undefined&&result.projectVersion!==serverVersion)||!project.nodes.some(n=>n.id===result.seedId)){flowMessage('Graph has changed since this evidence was collected. Rerun the workflow before importing.');return}
   transformState={provider:'Visual Workflow',nodeId:result.seedId,rows:[],kind:'visual-workflow'};
   showTransform('Visual Workflow · direct evidence','Only findings directly linked to the saved starting entity can be imported here. Downstream evidence stays in the workflow history.');
   showTransformRows(direct,'Verify and select citations before adding any graph relationships.');
  };buttons.append(review)}
 target.append(buttons);
}
flowEl('atlasFlowNew').onclick=flowNew;flowSaved.onchange=flowLoadSaved;
flowSeed.onchange=()=>{flowCurrent=null;flowSteps=[];flowEl('atlasFlowResults').replaceChildren();flowMessage('Starting entity changed; build a new workflow or reload a saved one.');flowRender()};
flowEl('atlasFlowAdd').onclick=()=>{if(flowSteps.length>=4)return;
 const used=new Set(flowSteps.map(s=>s.id));let n=1;while(used.has('s'+n))n++;
 flowSteps.push({id:'s'+n,source:'seed',transformId:''});flowRender()};
flowEl('atlasFlowPreview').onclick=()=>void flowCall('plan');
flowEl('atlasFlowSave').onclick=()=>void flowCall('save');
flowEl('atlasFlowExecute').onclick=()=>void flowCall('execute');
flowEl('atlasFlowRefreshRuns').onclick=()=>void flowLoadRuns();
async function flowOpen(){if(!activeProjectId||!serverReady){toast('Open an investigation first');return}
 const pid=activeProjectId,epoch=++flowEpoch;flowOverlay.hidden=false;flowMessage('Loading installed transforms and saved workflows…');
 flowBusy=false;flowCurrent=null;flowSteps=[];flowEl('atlasFlowResults').replaceChildren();
 flowSeed.replaceChildren();for(const node of project.nodes)flowOption(flowSeed,node.id,`${node.label} · ${node.type}`);
 try{const [catalog,definitions]=await Promise.all([api('/api/transforms/hub'),api(`/api/projects/${encodeURIComponent(pid)}/visual-workflows`)]);
  if(epoch!==flowEpoch||pid!==activeProjectId)return;
  flowCatalog=catalog.transforms||[];flowDefinitions=definitions||[];
  flowSaved.replaceChildren(flowOptionPlaceholder());for(const item of flowDefinitions)flowOption(flowSaved,item.id,item.name);
  flowEl('atlasFlowName').value='';flowMessage(`Ready. ${flowCatalog.length} installed adapters; up to four stages and eight lookups.`);flowRender();
 }catch(err){if(epoch===flowEpoch)flowMessage('Unable to load workflow designer: '+err.message)}
}
const flowMenu=opsMenuRefs.find(v=>v.button.textContent==='Research');
if(flowMenu){const entry=make('button','atlas-menu-item','Visual Workflow Builder');entry.type='button';entry.setAttribute('role','menuitem');
 entry.onclick=()=>{opsCloseMenus();void flowOpen()};flowMenu.popup.append(entry)}
