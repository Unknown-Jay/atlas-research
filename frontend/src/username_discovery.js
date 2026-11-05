// Atlas v0.28.1.1 — bounded public username discovery.
// Exact public APIs plus a public Telegram channel preview are reviewable;
// Instagram, Facebook and X are unchecked URL templates, not proof.
const discoveryBackdrop=document.createElement('div');
discoveryBackdrop.className='atlas-sources-backdrop';discoveryBackdrop.hidden=true;
discoveryBackdrop.innerHTML=`<form class="atlas-sources-dialog" id="atlasDiscoveryForm" role="dialog" aria-modal="true" aria-labelledby="atlasDiscoveryTitle">
 <div class="atlas-sources-header"><div><span class="atlas-sources-eyebrow">ATLAS / OSINT TRANSFORMS</span><h2 id="atlasDiscoveryTitle">Public username discovery</h2></div><button type="button" id="atlasDiscoveryClose" aria-label="Close username discovery">×</button></div>
 <p class="atlas-sources-description">Check exact public profiles on GitHub, GitLab, and Bluesky, plus a public Telegram channel preview where available. Matching usernames are candidate account associations, not evidence of one person controlling the accounts. No private-contact or account-recovery checks.</p>
 <label for="atlasDiscoveryHandle">Public username (not a URL or email)</label>
 <input id="atlasDiscoveryHandle" maxlength="32" required autocomplete="off" spellcheck="false" placeholder="examplehandle" />
 <p class="atlas-sources-hint">Submitting makes up to three public API requests and one public Telegram channel webpage request. Instagram, Facebook and X links remain UNCHECKED; a Telegram channel is not a personal account.</p>
 <div class="atlas-sources-actions"><button type="button" id="atlasDiscoveryCancel">Cancel</button><button type="submit" class="primary">Preview public profiles</button></div>
 </form>`;
document.body.append(discoveryBackdrop);
const discoveryInput=$('atlasDiscoveryHandle');
function discoveryOpen(handle=''){discoveryInput.value=handle||'';discoveryBackdrop.hidden=false;discoveryInput.focus()}
function discoveryClose(){discoveryBackdrop.hidden=true}
$('atlasDiscoveryClose').onclick=discoveryClose;$('atlasDiscoveryCancel').onclick=discoveryClose;
discoveryBackdrop.addEventListener('pointerdown',ev=>{if(ev.target===discoveryBackdrop)discoveryClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!discoveryBackdrop.hidden){discoveryClose();ev.stopImmediatePropagation()}},true);
function discoveryHandle(raw){
 const name=String(raw||'').trim().replace(/^@/,'');
 if(!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,28}[A-Za-z0-9_]$/.test(name)||name.includes('..'))throw Error('Enter a single public username, 2–30 characters; no URLs or emails');
 return name;
}
function discoveryCandidateLinks(metadata){
 const root=make('section','atlas-discovery-links');
 root.append(make('strong','','Other profile links / channel preview status'));
 root.append(make('p','fineprint','Only Telegram public CHANNEL pages may have been checked; other links are unchecked templates. A matching handle never proves a shared operator.'));
 const list=make('div','atlas-discovery-link-list');
 for(const item of (metadata.unverifiedLinks||[]).slice(0,8)){
  if(item?.importable!==false)continue;
  // Values come from the fixed backend templates; reject anything else before creating a link.
  let url;try{url=new URL(item.url)}catch(_){continue}
  if(url.protocol!=='https:'||!['www.instagram.com','www.facebook.com','x.com','t.me'].includes(url.hostname)||url.username||url.password)continue;
  const a=document.createElement('a');a.textContent=String(item.platform||'Public profile')+' — '+(item.status==='found'?'public channel preview found':item.status==='no_public_channel_preview'?'no public channel preview':item.status==='not_checked'?'unchecked':item.status==='inapplicable'?'not checked (invalid handle)':item.status==='disabled'?'disabled':'inconclusive / unavailable');a.href=url.href;a.target='_blank';a.rel='noopener noreferrer';list.append(a);
 }
 if(!list.children.length)list.append(make('small','','No URL templates available for this handle.'));
 root.append(list);return root;
}
async function discoveryInspect(node){
 if(!node)return;
 const nodeId=node.id,projectId=activeProjectId;
 transformState={provider:'Atlas Public Username Discovery',nodeId,rows:[],kind:'username-discovery'};
 showTransform('Public username discovery','Review independently: an exact account match does not identify the operator or prove cross-platform control.');
 $('transformBody').append(make('p','subtle','Checking up to three public APIs and one public Telegram channel preview…'));
 try{
  const response=await api('/api/transforms/username-discovery',{method:'POST',body:JSON.stringify({username:node.label})});
  if(transformState?.kind!=='username-discovery'||transformState.nodeId!==nodeId||activeProjectId!==projectId)return;
  transformState.provider=response.provider;
  showTransformRows(response.findings||[],response.notice||'');
  const checks=response.metadata?.providerChecks||[];
  $('transformBody').prepend(make('div','atlas-sources-result','Checks: '+checks.map(c=>`${c.provider}: ${c.status}`).join(' · ')+'\nNo platform match proves a common operator.'));
  $('transformBody').append(discoveryCandidateLinks(response.metadata||{}));
  $('transformFallback').hidden=true;
 }catch(err){
  if(transformState?.kind!=='username-discovery'||transformState.nodeId!==nodeId||activeProjectId!==projectId)return;
  $('transformBody').replaceChildren(make('div','transformnote','Public username lookup unavailable: '+String(err.message||err)));
  $('commitTransform').disabled=true;$('transformFallback').hidden=true;
 }
}
$('atlasDiscoveryForm').addEventListener('submit',ev=>{
 ev.preventDefault();try{
  const handle=discoveryHandle(discoveryInput.value);
  const node=srcFindOrAdd('bluesky',handle); // Existing lead creation; no profile edges committed.
  discoveryClose();select('node',node.id);void discoveryInspect(node);
 }catch(err){toast(String(err.message||err))}
});
const discoveryPreviousDetails=renderDetails;
renderDetails=function(){
 discoveryPreviousDetails();
 const node=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
 if(node?.type!=='Username')return;
 const row=make('div','actionrow atlas-sources-inline');const button=make('button','button','Discover public profiles');
 button.type='button';button.onclick=()=>discoveryOpen(node.label);row.append(button);$('details').append(row);
};
const discoveryResearch=opsMenuRefs.find(v=>v.button.textContent==='Research');
if(discoveryResearch){
 const item=document.createElement('button');item.type='button';item.className='atlas-menu-item';item.setAttribute('role','menuitem');
 item.append(make('span','','Public Username Discovery'),make('small','','Public profiles / candidates'));
 item.onclick=()=>{opsCloseMenus();const node=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;discoveryOpen(node?.type==='Username'?node.label:'')};
 discoveryResearch.popup.append(item);
}
opsCompletions.push('discover username');
const discoveryPreviousOps=opsExecute;
opsExecute=async function(raw){
 const tokens=opsTokens(String(raw||'').trim());
 if((tokens[0]||'').toLowerCase()!=='discover'){
  await discoveryPreviousOps(raw);
  if((tokens[0]||'').toLowerCase()==='help')opsPrint('DISCOVER\n  discover username <public-handle>   Open the public profile discovery form');
  return;
 }
 if((tokens[1]||'').toLowerCase()==='username'&&tokens.length===3){
  try{discoveryOpen(discoveryHandle(tokens[2]));return opsPrint('Opened public username discovery preview','success')}
  catch(err){return opsPrint(String(err.message||err),'error')}
 }
 opsPrint('Usage: discover username <public-handle>','error');
};
