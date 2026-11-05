// Atlas v0.26 — Advanced Investigation. No automatic entity merging or graph changes.
const advLayer = document.createElement('div');
advLayer.className='atlas-adv-backdrop';
advLayer.hidden=true;
advLayer.innerHTML=`<section class="atlas-adv-panel" role="dialog" aria-modal="true" aria-labelledby="atlasAdvTitle">
 <header class="atlas-adv-header"><div><span class="atlas-adv-eyebrow">ATLAS / RESEARCH INTELLIGENCE</span><h2 id="atlasAdvTitle">Advanced investigation</h2><p>Search, resolve candidates, audit evidence, and stage bounded enrichment.</p></div><button type="button" id="advClose" aria-label="Close advanced investigation">×</button></header>
 <nav class="atlas-adv-tabs" aria-label="Investigation tools">
  <button data-advtab="search" type="button">Cross-source search</button>
  <button data-advtab="resolution" type="button">Entity candidates</button>
  <button data-advtab="quality" type="button">Evidence audit</button>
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
 advLayer.hidden=false;advTab=['search','resolution','quality','bulk'].includes(tab)?tab:'search';
 for(const b of advLayer.querySelectorAll('[data-advtab]')){const active=b.dataset.advtab===advTab;b.classList.toggle('active',active);b.setAttribute('aria-selected',String(active))}
 advBody.replaceChildren();advStatusText('');
 if(!activeProjectId||!serverReady){advBody.append(advElem('p','atlas-adv-warning','Open a database investigation first.'));return}
 if(advTab==='search')advSearchPanel();
 if(advTab==='resolution')void advResolution();
 if(advTab==='quality')void advAudit();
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
if(advResearchMenu){const item=advElem('button','atlas-menu-item');item.type='button';item.setAttribute('role','menuitem');item.append(advElem('span','','Advanced Investigation'),advElem('small','','Search / Entity resolution / Evidence / Bulk'));
 item.onclick=()=>{opsCloseMenus();advOpen('search')};advResearchMenu.popup.append(item)}
opsCompletions.push('investigate search','investigate resolve','investigate evidence','investigate bulk');
const advOldCommand=opsExecute;
opsExecute=async function(raw){const tokens=opsTokens(String(raw||'').trim());if((tokens[0]||'').toLowerCase()!=='investigate'){
 await advOldCommand(raw);if((tokens[0]||'').toLowerCase()==='help')opsPrint('INVESTIGATION\n  investigate search\n  investigate resolve\n  investigate evidence\n  investigate bulk');return}
 opsPrint('atlas > '+String(raw||'').trim(),'prompt');const page=({search:'search',resolve:'resolution',evidence:'quality',bulk:'bulk'})[(tokens[1]||'search').toLowerCase()];
 if(!page)return opsPrint('Usage: investigate search | resolve | evidence | bulk','error');advOpen(page);opsPrint('Advanced Investigation opened.','success')};
