// Atlas v0.26 — Advanced Investigation. No automatic entity merging or graph changes.
const advLayer = document.createElement('div');
advLayer.className='atlas-adv-backdrop';
advLayer.hidden=true;
advLayer.innerHTML=`<section class="atlas-adv-panel" role="dialog" aria-modal="true" aria-labelledby="atlasAdvTitle">
 <header class="atlas-adv-header"><div><span class="atlas-adv-eyebrow">ATLAS / RESEARCH INTELLIGENCE</span><h2 id="atlasAdvTitle">Advanced investigation</h2><p>Search, review relationship evidence, resolve candidates, and stage bounded enrichment.</p></div><button type="button" id="advClose" aria-label="Close advanced investigation">×</button></header>
 <nav class="atlas-adv-tabs" aria-label="Investigation tools">
  <button data-advtab="search" type="button">Cross-source search</button>
  <button data-advtab="resolution" type="button">Entity candidates</button>
  <button data-advtab="quality" type="button">Evidence audit</button>
  <button data-advtab="correlations" type="button">Correlations</button>
  <button data-advtab="briefing" type="button">Briefing</button>
  <button data-advtab="analysis" type="button">Analysis</button>
  <button data-advtab="bulk" type="button">Bulk enrichment</button>
 </nav><div id="advBody" class="atlas-adv-body"></div><footer id="advStatus" role="status" aria-live="polite"></footer>
</section>`;
document.body.append(advLayer);
const advBody=$('advBody'),advStatus=$('advStatus');
let advTab='search';
function advElem(tag,cls,txt){const el=document.createElement(tag);if(cls)el.className=cls;if(txt!==undefined)el.textContent=String(txt);return el}
function advButton(label,fn,primary=false){const b=advElem('button',primary?'atlas-adv-action primary':'atlas-adv-action',label);b.type='button';b.onclick=fn;return b}
function advStatusText(message){advStatus.textContent=message||''}
function advClose(){advLayer.hidden=true}
$('advClose').onclick=advClose;
advLayer.addEventListener('pointerdown',ev=>{if(ev.target===advLayer)advClose()});
function advOpen(tab='search'){
 advLayer.hidden=false;advTab=['search','resolution','quality','correlations','briefing','analysis','bulk'].includes(tab)?tab:'search';
 for(const b of advLayer.querySelectorAll('[data-advtab]')){const active=b.dataset.advtab===advTab;b.classList.toggle('active',active);b.setAttribute('aria-selected',String(active))}
 advBody.replaceChildren();advStatusText('');
 if(!activeProjectId||!serverReady){advBody.append(advElem('p','atlas-adv-warning','Open a database investigation first.'));return}
 if(advTab==='search')advSearchPanel();
 if(advTab==='resolution')void advResolution();
 if(advTab==='quality')void advAudit();
 if(advTab==='correlations')void advCorrelations();
 if(advTab==='briefing')void advBriefing();
 if(advTab==='analysis')void advAnalysis();
 if(advTab==='bulk')advBulkPanel();
}
for(const b of advLayer.querySelectorAll('[data-advtab]'))b.onclick=()=>advOpen(b.dataset.advtab);
function advNodeAction(row){return advButton('Inspect entity',()=>{advClose();select('node',row.id)},false)}
async function advGet(path, opts){return api(`/api/projects/${encodeURIComponent(activeProjectId)}/investigation/${path}`,opts)}
function advSearchPanel(){
 const form=advElem('form','atlas-adv-search');const input=advElem('input'),selectType=advElem('select');
 input.placeholder='Search saved labels, descriptions, providers, citations…';input.maxLength=130;input.minLength=2;input.required=true;
 selectType.append(new Option('All entity types','All'));
 for(const type of ['Domain','Website','IP Address','Phone','Organization','Person','Place','Event','Email','Username','Document','Dataset'])selectType.append(new Option(type,type));
 const results=advElem('div','atlas-adv-results');form.append(input,selectType,advButton('Search',()=>{},true));
 form.lastChild.type='submit';form.onsubmit=async ev=>{
  ev.preventDefault();results.replaceChildren();advStatusText('Searching saved investigation…');const pid=activeProjectId;
  try{await settleWrites();const data=await advGet('search',{method:'POST',body:JSON.stringify({query:input.value,entityType:selectType.value})});
   if(activeProjectId!==pid)return;advStatusText(`Found ${data.totals.entities} entities, ${data.totals.relationships} relationships, ${data.totals.sources} case sources${data.truncated?' (limited view)':''}`);
   for(const [title,key] of [['Entities','entities'],['Relationships','relationships'],['Case sources','sources']]){
    results.append(advElem('h3','',`${title} (${data.totals[key]})`));
    for(const item of data[key]){const row=advElem('article','atlas-adv-record');row.append(advElem('strong','',item.label||item.title),advElem('small','',item.type||item.confidence||item.citation||''));
     if(key==='entities')row.append(advNodeAction(item));
     if(key==='relationships')row.append(advElem('small','',`${item.source} → ${item.target} · ${item.citation||'No citation'}`));
     if(key==='sources')row.append(advElem('small','',item.url||''));
     results.append(row)}
   }
  }catch(err){advStatusText('Search failed: '+err.message)}
 };
 advBody.append(form,results);input.focus();
}
async function advResolution(){
 advBody.append(advElem('p','atlas-adv-description','Potential duplicate records only. A matching name or identifier never proves that two accounts belong to the same individual. Atlas does not merge entities automatically.'));
 const list=advElem('div','atlas-adv-results');advBody.append(list);advStatusText('Comparing saved identifiers…');const pid=activeProjectId;
 try{await settleWrites();const data=await advGet('resolve');if(activeProjectId!==pid)return;
  advStatusText(`${data.candidates.length} candidate pairs${data.truncated?' (limited to 40)':''}. Review each independently.`);
  if(!data.candidates.length)list.append(advElem('p','atlas-adv-description','No candidate duplicates found with conservative matching rules.'));
  for(const candidate of data.candidates){const row=advElem('article','atlas-adv-record');row.append(advElem('strong','',`${candidate.left.label}  ↔  ${candidate.right.label}`),advElem('small','',`${candidate.rule} · ${candidate.strength} · ${candidate.left.type}`),advElem('p','',candidate.explanation));
   const actions=advElem('div','atlas-adv-actions');actions.append(advNodeAction(candidate.left),advNodeAction(candidate.right));row.append(actions);list.append(row)}
 }catch(err){advStatusText('Candidate analysis failed: '+err.message)}
}
async function advAudit(){
 advBody.append(advElem('p','atlas-adv-description','These checks detect missing provenance metadata, not whether an external source is accurate.'));const results=advElem('div','atlas-adv-results');advBody.append(results);advStatusText('Auditing saved evidence…');const pid=activeProjectId;
 try{await settleWrites();const data=await advGet('evidence-audit');if(activeProjectId!==pid)return;
  const s=data.summary;advStatusText(`${s.sourceBackedRelationships}/${s.relationships} relationships have a citation or URL; ${s.flaggedRelationships} have metadata flags.`);
  for(const [key,value] of Object.entries(s.counts))results.append(advElem('div','atlas-adv-count',`${key.replaceAll('_',' ')}: ${value}`));
  for(const flag of data.flags){const row=advElem('article','atlas-adv-record');row.append(advElem('strong','',flag.label||flag.id),advElem('small','',`${flag.source} → ${flag.target} · ${flag.reasons.join(', ')}`));results.append(row)}
  if(!data.flags.length)results.append(advElem('p','atlas-adv-description','No missing-evidence metadata flags found.'));
 }catch(err){advStatusText('Evidence audit failed: '+err.message)}
}
// Atlas v0.28.5 — evidence correlation is read-only; no score, merge, or import.
async function advCorrelations(){
 advBody.append(advElem('p','atlas-adv-description','Review repeated citations, separate publisher references and explicitly conflicting directional claims. These are leads, not verification, confidence probabilities or proof of shared control.'));
 const picker=advElem('select','atlas-adv-filter');
 for(const [value,label] of [['all','All review signals'],['explicit_claim_tension','Potentially conflicting claims'],['multiple_publisher_domains','Multiple publisher domains'],['reused_reference','Repeated reference'],['missing_reference','Missing source reference']])picker.append(new Option(label,value));
 picker.setAttribute('aria-label','Filter relationship review signals');
 const results=advElem('div','atlas-adv-results');advBody.append(picker,results);
 const pid=activeProjectId;advStatusText('Comparing saved relationship evidence…');
 try{
  await settleWrites();
  if(activeProjectId!==pid||advTab!=='correlations')return;
  const data=await api(`/api/projects/${encodeURIComponent(pid)}/investigation/correlations`);
  if(activeProjectId!==pid||advTab!=='correlations')return;
  const s=data.summary;
  advStatusText(`${s.reviewGroups} review groups across ${s.relationships} saved relationships${data.truncated?' (first 80 shown)':''}. No graph changes.`);
  const renderGroups=()=>{
   results.replaceChildren();let visible=data.groups.filter(g=>picker.value==='all'||g.signals.includes(picker.value));
   for(const g of visible){
    const row=advElem('article','atlas-adv-record');
    row.append(advElem('strong','',`${g.source.label} → ${g.predicate} → ${g.target.label}`));
    row.append(advElem('small','',`${g.assertionCount} saved assertions · ${g.distinctReferenceCount} distinct references · ${g.publisherDomainCount} publisher domains`));
    row.append(advElem('p','',g.signals.map(signal=>signal.replaceAll('_',' ')).join(' · ')));
    const detail=advElem('details','atlas-adv-evidence');
    const summary=advElem('summary','',`Inspect ${g.assertions.length} evidence records${g.assertionsTruncated?' (limited to 16)':''}`);detail.append(summary);
    for(const a of g.assertions){
     const evidence=advElem('div','atlas-adv-evidence-item');
     evidence.append(advElem('strong','',`${a.label} · ${a.confidence}`));
     evidence.append(advElem('small','',`${a.provider||'No provider'} · ${a.observedAt||'No observation date'} · ${a.polarity} · ${a.hasReference?'Source referenced':'No source reference'}`));
     if(a.citation)evidence.append(advElem('p','',a.citation));
     if(a.notes)evidence.append(advElem('p','',a.notes));
     if(a.url){try{const parsed=new URL(a.url);if(['http:','https:'].includes(parsed.protocol)){
       const link=advElem('a','','Open saved source');link.href=parsed.href;link.target='_blank';link.rel='noopener noreferrer';evidence.append(link);
     }}catch(_err){/* malformed saved URL remains unlinked */}}
     evidence.append(advButton('Inspect relationship',()=>{advClose();select('edge',a.id)}));
     detail.append(evidence);
    }
    row.append(detail);results.append(row);
   }
   if(!visible.length)results.append(advElem('p','atlas-adv-description','No saved relationship groups match this review filter.'));
   results.append(advElem('p','atlas-adv-description',data.methodology));
  };
  picker.onchange=renderGroups;renderGroups();
 }catch(err){if(activeProjectId===pid&&advTab==='correlations')advStatusText('Correlation review failed: '+err.message)}
}
// Atlas v0.29.0 — source-linked local investigation briefing; read-only.
async function advBriefing(){
 advBody.append(advElem('p','atlas-adv-description','A structured briefing from saved topology and evidence records only. No model-generated conclusions or external lookups. Inspect every suggested lead before acting.'));
 const results=advElem('div','atlas-adv-results');advBody.append(results);
 const pid=activeProjectId;advStatusText('Building a source-linked investigation briefing…');
 try{
  await settleWrites();
  if(activeProjectId!==pid||advTab!=='briefing'||advLayer.hidden)return;
  const data=await api(`/api/projects/${encodeURIComponent(pid)}/investigation/briefing`);
  if(activeProjectId!==pid||advTab!=='briefing'||advLayer.hidden)return;
  advStatusText(`Briefing from ${data.summary.entities} entities and ${data.summary.relationships} saved relationships; no changes made.`);
  const safeInspect=(kind,id)=>{
   if(activeProjectId!==pid||serverVersion!==data.version){advStatusText('Investigation changed. Reopen the briefing before inspecting its records.');return}
   advClose();select(kind,id);
  };
  const section=(label,description)=>{
   const wrap=advElem('section','atlas-adv-section');wrap.append(advElem('h3','',label));
   if(description)wrap.append(advElem('p','atlas-adv-description',description));results.append(wrap);return wrap;
  };
  const record=(wrap,heading,meta,body)=>{
   const row=advElem('article','atlas-adv-record');row.append(advElem('strong','',heading));
   if(meta)row.append(advElem('small','',meta));if(body)row.append(advElem('p','',body));wrap.append(row);return row;
  };
  const evidence=(target,items)=>{
   if(!items||!items.length)return;
   const detail=advElem('details','atlas-adv-evidence');
   detail.append(advElem('summary','',`Inspect ${items.length} saved relationship references`));
   for(const item of items){
    const line=advElem('div','atlas-adv-evidence-item');
    line.append(advElem('strong','',`${item.source} → ${item.label} → ${item.target}`));
    line.append(advElem('small','',`${item.confidence||'Unverified'} · ${item.provider||'No provider'} · ${item.observedAt||'No observation date'} · ${item.id}`));
    if(item.citation)line.append(advElem('p','',item.citation));
    if(item.url){try{const url=new URL(item.url);if(['https:','http:'].includes(url.protocol)){
     const link=advElem('a','','Open saved source');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';line.append(link);
    }}catch(_e){/* Saved malformed source URLs stay as plain citations. */}}
    line.append(advButton('Inspect relationship',()=>safeInspect('edge',item.id)));
    detail.append(line);
   }
   target.append(detail);
  };
  const sum=data.summary;
  const overview=section('Investigation coverage','Counts describe saved records, not verified facts.');
  const stats=advElem('div','atlas-adv-brief-stats');
  for(const [label,value] of [['Entities',sum.entities],['Relationships',sum.relationships],['Source-referenced',sum.sourceReferencedRelationships],['Network components',sum.components],['Structural connectors',sum.structuralConnectors],['Claim-tension groups',sum.explicitClaimTensions]]){
   const tile=advElem('div','atlas-adv-brief-stat');tile.append(advElem('strong','',value),advElem('small','',label));stats.append(tile);
  }
  overview.append(stats);
  const hubs=section('Central network anchors','Ranked by distinct connections and peripheral neighbors; structural role is not actor attribution.');
  for(const hub of data.hubs){
   const row=record(hubs,hub.entity.label,`${hub.entity.type} · ${hub.distinctNeighbors} neighbors · ${hub.peripheralNeighbors} peripheral · ${hub.sourceReferencedRelationships}/${hub.savedRelationships} source-referenced relationships`);
   row.append(advButton('Inspect entity',()=>safeInspect('node',hub.entity.id)));evidence(row,hub.evidence);
  }
  if(!data.hubs.length)hubs.append(advElem('p','atlas-adv-description','No connected hubs in the saved graph.'));
  const connectors=section('Connecting points','These entities are structural articulation points; even a two-link entity can connect otherwise separate subgraphs.');
  for(const bridge of data.connectors){
   const row=record(connectors,bridge.entity.label,`${bridge.entity.type} · ${bridge.distinctNeighbors} neighbors · ${bridge.sourceReferencedRelationships}/${bridge.savedRelationships} source-referenced relationships`,bridge.reason);
   row.append(advButton('Inspect entity',()=>safeInspect('node',bridge.entity.id)));evidence(row,bridge.evidence);
  }
  if(!data.connectors.length)connectors.append(advElem('p','atlas-adv-description','No articulation points identified.'));
  const reviews=section('Evidence patterns for review','Potentially conflicting assertions and repeated or multi-publisher references still require independent source verification.');
  for(const group of data.evidenceReviews){
   const row=record(reviews,`${group.source.label} → ${group.predicate} → ${group.target.label}`,
    `${group.assertionCount} saved assertions · ${group.signals.join(', ')}`);
   evidence(row,group.evidence);
  }
  if(!data.evidenceReviews.length)reviews.append(advElem('p','atlas-adv-description','No highlighted correlation patterns in the displayed review groups.'));
  const gaps=section('Research gaps and next checks','Suggestions are derived from missing metadata and structural positions, not discovered facts.');
  for(const gap of data.researchGaps){
   const row=record(gaps,gap.title,gap.code.replaceAll('_',' '),gap.explanation);
   if(gap.entityId)row.append(advButton('Inspect entity',()=>safeInspect('node',gap.entityId)));
   for(const eid of gap.edgeIds)row.append(advButton(`Inspect link ${eid}`,()=>safeInspect('edge',eid)));
  }
  if(!data.researchGaps.length)gaps.append(advElem('p','atlas-adv-description','No specific research gaps surfaced by these conservative rules.'));
  results.append(advElem('p','atlas-adv-description',data.methodology));
 }catch(err){if(activeProjectId===pid&&advTab==='briefing')advStatusText('Investigation briefing failed: '+err.message)}
}
// Atlas v0.29.1 — AI-ready, strictly deterministic investigation analysis.
// The panel never calls /assistant or any third-party provider.
async function advAnalysis(){
 advBody.append(advElem('p','atlas-adv-description',
  'Evidence-linked analysis from saved records. Deterministic rules only: no AI model, external request, source verification, or automatic graph changes.'));
 const actions=advElem('div','atlas-adv-actions');
 const disclaimer=advElem('p','atlas-adv-warning','Saved citations and graph topology are leads, not independently verified findings or identity/ownership conclusions.');
 advBody.append(disclaimer,actions);
 const results=advElem('div','atlas-adv-results');advBody.append(results);
 const pid=activeProjectId;advStatusText('Preparing the local analysis workspace…');
 try{
  await settleWrites();
  if(activeProjectId!==pid||advTab!=='analysis'||advLayer.hidden)return;
  const data=await api(`/api/projects/${encodeURIComponent(pid)}/investigation/analysis-workspace`);
  if(activeProjectId!==pid||advTab!=='analysis'||advLayer.hidden)return;
  const current=()=>activeProjectId===pid&&serverVersion===data.version&&!advLayer.hidden&&advTab==='analysis';
  const safeInspect=(kind,id)=>{
   if(!current()){advStatusText('Investigation changed. Reopen Analysis to inspect the current saved records.');return}
   advClose();select(kind,id);
  };
  advStatusText(`Local analysis ready: ${data.findings.length} review observations, ${data.researchQuestions.length} research questions. No AI call or graph change.`);
  const mode=advElem('div','atlas-adv-ai-state');
  mode.append(advElem('strong','','Deterministic · no model invoked'));
  mode.append(advElem('small','',data.provider.assistantConfigured
   ? 'An optional assistant is configured elsewhere in Atlas; this workspace did not use it.'
   : 'No API key is needed. Optional model-assisted synthesis can be added later with explicit consent.'));
  actions.append(mode);
  const section=(title,description)=>{
   const box=advElem('section','atlas-adv-section');box.append(advElem('h3','',title));
   if(description)box.append(advElem('p','atlas-adv-description',description));results.append(box);return box;
  };
  const refs=new Map(data.references.map(item=>[item.ref,item]));
  const citations=(parent,ids)=>{
   const shown=(ids||[]).map(id=>refs.get(id)).filter(Boolean);
   if(!shown.length){parent.append(advElem('small','atlas-adv-unsourced','No saved citation or URL in these displayed records.'));return}
   const details=advElem('details','atlas-adv-evidence');
   details.append(advElem('summary','',`Inspect ${shown.length} saved source reference(s)`));
   for(const item of shown){
    const row=advElem('div','atlas-adv-evidence-item');
    row.append(advElem('strong','',`[${item.ref}] ${item.from} → ${item.relationship} → ${item.to}`));
    row.append(advElem('small','',`${item.confidence||'Unverified'} · ${item.provider||'No provider'} · ${item.observedAt||'No date'}`));
    if(item.citation)row.append(advElem('p','',item.citation));
    if(item.url){try{const target=new URL(item.url);if(['https:','http:'].includes(target.protocol)){
     const a=advElem('a','','Open saved source');a.href=target.href;a.rel='noopener noreferrer';a.target='_blank';row.append(a);
    }}catch(_e){/* Invalid URLs are not rendered as navigable links. */}}
    row.append(advButton('Inspect relationship',()=>safeInspect('edge',item.edgeId)));
    details.append(row);
   }
   parent.append(details);
  };
  const overview=section('Saved investigation overview','This is a descriptive inventory, not an inferred real-world conclusion.');
  overview.append(advElem('p','atlas-adv-analysis-summary',data.overview));
  const findings=section('Evidence-linked observations',
   'Review saved claim signals and structural patterns. References identify original graph edges, not independently confirmed facts.');
  for(const item of data.findings){
   const card=advElem('article','atlas-adv-record');
   card.append(advElem('strong','',`${item.id} · ${item.title}`));
   card.append(advElem('small','',`${item.kind.replaceAll('_',' ')} · ${item.reviewStatus} · ${item.evidenceRefs.length} cited graph record(s)`));
   card.append(advElem('p','',item.statement));
   if(item.entityId)card.append(advButton('Inspect entity',()=>safeInspect('node',item.entityId)));
   citations(card,item.evidenceRefs);findings.append(card);
  }
  if(!data.findings.length)findings.append(advElem('p','atlas-adv-description','No review observations available. A sparse graph is not evidence of no risk.'));
  const questions=section('Suggested research questions',
   'Checks to perform manually. These are prompts, not claims that a relationship exists.');
  for(const item of data.researchQuestions){
   const card=advElem('article','atlas-adv-record');card.append(advElem('strong','',`${item.id} · ${item.question}`));
   card.append(advElem('p','',item.explanation));
   if(item.entityId)card.append(advButton('Inspect entity',()=>safeInspect('node',item.entityId)));
   for(const edgeId of item.edgeIds.slice(0,3))card.append(advButton('Inspect link '+edgeId,()=>safeInspect('edge',edgeId)));
   citations(card,item.evidenceRefs);questions.append(card);
  }
  if(!data.researchQuestions.length)questions.append(advElem('p','atlas-adv-description','No specific follow-up questions generated from the saved metadata.'));
  const limits=section('Methodology and boundaries','Data remains within Atlas in this release.');
  limits.append(advElem('p','atlas-adv-description',data.methodology));
  if(Object.values(data.truncated).some(Boolean))limits.append(advElem('p','atlas-adv-warning',
   'Some records were omitted by analysis display limits. Return to the source graph for comprehensive review.'));
 }catch(err){if(activeProjectId===pid&&advTab==='analysis')advStatusText('Analysis workspace failed: '+err.message)}
}
const ADV_PROVIDER_BY_TYPE={'IP Address':['ripestat'],'Dataset':['ripestat'],'Organization':['gleif'],'Username':['bluesky','mastodon']};
function advBulkPanel(){
 advBody.append(advElem('p','atlas-adv-description','Preview public-source lookups for up to four saved entities. Paid providers are excluded. Each response is reviewed separately before importing anything.'));
 let ids=[...opsSelected].filter(id=>project.nodes.some(n=>n.id===id));
 if(!ids.length&&selected?.kind==='node')ids=[selected.id];
 const compatible=ids.map(id=>project.nodes.find(n=>n.id===id)).filter(n=>n&&ADV_PROVIDER_BY_TYPE[n.type] && !(n.type==='Dataset'&&!/^AS\d+$/i.test(n.label)));
 if(!compatible.length){advBody.append(advElem('p','atlas-adv-warning','Select compatible saved IP Address, ASN Dataset, Organization, or Username nodes on the graph first.'));return}
 if(compatible.length>4)advBody.append(advElem('p','atlas-adv-warning',`Using the first 4 of ${compatible.length} selected compatible entities.`));
 const configs=[],form=advElem('form','atlas-adv-bulk'),results=advElem('div','atlas-adv-results');
 for(const node of compatible.slice(0,4)){const row=advElem('label','atlas-adv-bulkrow');row.append(advElem('strong','',`${node.type} · ${node.label}`));const dropdown=advElem('select');
  for(const provider of ADV_PROVIDER_BY_TYPE[node.type])dropdown.append(new Option(provider,provider));
  row.append(dropdown);configs.push({entityId:node.id,dropdown});form.append(row)}
 const submit=advButton('Preview public findings',()=>{},true);submit.type='submit';form.append(submit);
 form.onsubmit=async ev=>{ev.preventDefault();submit.disabled=true;results.replaceChildren();advStatusText('Running bounded public-source lookups…');const pid=activeProjectId;
  try{await settleWrites();const data=await advGet('bulk-preview',{method:'POST',body:JSON.stringify({projectVersion:serverVersion,requests:configs.map(x=>({entityId:x.entityId,provider:x.dropdown.value}))})});
   if(activeProjectId!==pid)return;advStatusText(`${data.totalFindings} candidate findings across ${data.results.length} lookups. Nothing has been imported.`);
   for(const result of data.results){const row=advElem('article','atlas-adv-record');row.append(advElem('strong','',`${result.entityLabel} — ${result.provider}`),advElem('small','',`${result.status} · ${result.findings.length} findings`),advElem('p','',result.error||result.notice||'Review source metadata before use.'));
    if(result.findings.length)row.append(advButton('Review these findings',()=>{
     const parent=project.nodes.find(n=>n.id===result.entityId);if(!parent){advStatusText('Source entity no longer exists');return}
     advClose();transformState={provider:result.provider.toUpperCase(),nodeId:parent.id,rows:[],kind:'advanced-batch'};
     showTransform('Bulk enrichment — '+result.provider,`Review observations for ${parent.label}. No automatic matching, merging, or import.`);
     showTransformRows(result.findings,result.notice||'Check source identity and timestamps before import.');$('transformFallback').hidden=true;
    },true));results.append(row)}
  }catch(err){advStatusText('Bulk preview failed: '+err.message)}finally{submit.disabled=false}
 };
 advBody.append(form,results);
}
const advResearchMenu=opsMenuRefs.find(v=>v.button.textContent==='Research');
if(advResearchMenu){const item=advElem('button','atlas-menu-item');item.type='button';item.setAttribute('role','menuitem');item.append(advElem('span','','Advanced Investigation'),advElem('small','','Search / Resolution / Evidence / Correlations / Briefing / Analysis / Bulk'));
 item.onclick=()=>{opsCloseMenus();advOpen('search')};advResearchMenu.popup.append(item)}
opsCompletions.push('investigate search','investigate resolve','investigate evidence','investigate correlate','investigate brief','investigate analyze','investigate bulk');
const advOldCommand=opsExecute;
opsExecute=async function(raw){const tokens=opsTokens(String(raw||'').trim());if((tokens[0]||'').toLowerCase()!=='investigate'){
 await advOldCommand(raw);if((tokens[0]||'').toLowerCase()==='help')opsPrint('INVESTIGATION\n  investigate search\n  investigate resolve\n  investigate evidence\n  investigate correlate\n  investigate brief\n  investigate analyze\n  investigate bulk');return}
 opsPrint('atlas > '+String(raw||'').trim(),'prompt');const page=({search:'search',resolve:'resolution',evidence:'quality',correlate:'correlations',brief:'briefing',analyze:'analysis',bulk:'bulk'})[(tokens[1]||'search').toLowerCase()];
 if(!page)return opsPrint('Usage: investigate search | resolve | evidence | correlate | brief | analyze | bulk','error');advOpen(page);opsPrint('Advanced Investigation opened.','success')};
