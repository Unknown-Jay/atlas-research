// Atlas v0.14 — exact public GitHub/GitLab profiles. No identity auto-correlation.
const socialBackdrop=document.createElement('div');
socialBackdrop.className='atlas-social-backdrop';socialBackdrop.hidden=true;
socialBackdrop.innerHTML=`<form class="atlas-social-dialog" id="atlasSocialForm" role="dialog" aria-modal="true" aria-labelledby="atlasSocialTitle">
<h2 id="atlasSocialTitle">Social Intelligence</h2>
<p>Find a public profile for an exact username. A matching handle is not evidence that profiles on different services belong to the same person.</p>
<label for="atlasSocialPlatform">Public provider</label><select id="atlasSocialPlatform"><option value="github">GitHub</option><option value="gitlab">GitLab</option></select>
<label for="atlasSocialUsername">Exact username</label><input id="atlasSocialUsername" required maxlength="70" autocomplete="off" spellcheck="false" placeholder="example_handle" />
<div class="atlas-social-actions"><button type="button" id="atlasSocialCancel">Cancel</button><button type="submit">Inspect public profile</button></div></form>`;
document.body.append(socialBackdrop);
const socialPlatform=$('atlasSocialPlatform'),socialUsername=$('atlasSocialUsername');
function socialOpen(platform='github',username=''){
 socialPlatform.value=platform==='gitlab'?'gitlab':'github';socialUsername.value=username;
 socialBackdrop.hidden=false;socialUsername.focus();
}
function socialClose(){socialBackdrop.hidden=true}
$('atlasSocialCancel').onclick=socialClose;
socialBackdrop.addEventListener('pointerdown',ev=>{if(ev.target===socialBackdrop)socialClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!socialBackdrop.hidden){socialClose();ev.stopImmediatePropagation()}},true);
function socialFindOrAdd(raw){
 const username=raw.trim().replace(/^@/,'');
 if(!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(username))throw Error('Enter a username, not a URL or email');
 let n=project.nodes.find(n=>n.type==='Username'&&n.label.toLowerCase()===username.toLowerCase());
 if(n)return n;
 if(project.nodes.length>=2000)throw Error('Entity limit reached');
 n={id:generateId('n'),type:'Username',label:username,x:(Math.random()-.5)*350,y:(Math.random()-.5)*230,
 description:'Analyst-entered username lead. No identity attribution has been established.',
 citation:'Analyst-entered lead',url:'',externalId:''};
 project.nodes.push(n);refresh();return n;
}
async function socialInspect(node,platform='github'){
 if(!node||node.type!=='Username')return toast('Select a Username entity');
 transformState={provider:platform==='github'?'Github Social Intelligence':'Gitlab Social Intelligence',nodeId:node.id,rows:[],kind:'social'};
 showTransform('Public profile — '+(platform==='github'?'GitHub':'GitLab'),
 'Exact username lookup. Only the matching public profile is offered for import. Do not infer identity or account ownership.');
 $('transformBody').append(make('p','subtle','Requesting public profile metadata…'));
 try{
  const result=await api('/api/transforms/social/username',{method:'POST',body:JSON.stringify({platform,username:node.label})});
  if(transformState?.kind!=='social'||transformState.nodeId!==node.id)return;
  transformState.provider=result.provider;
  showTransformRows(result.findings||[],result.notice||'');
  const m=result.metadata||{};
  const summary=[
    `Provider: ${m.platform||platform}  ·  Lookup: ${result.status||'unknown'}`,
    `Handle: ${m.username||node.label}`,
    m.publicDisplayName?`Public display name (self-declared): ${m.publicDisplayName}`:'',
    m.publicBio?`Public biography (self-declared): ${m.publicBio}`:'',
    m.accountId?`Provider account ID: ${m.accountId}`:'',
    'Identity verified: NO · Cross-platform identity match: NOT ATTEMPTED'
  ].filter(Boolean).join('\n');
  $('transformBody').prepend(make('div','atlas-social-result',summary));
  $('transformFallback').hidden=true;
 }catch(err){
  if(transformState?.kind!=='social'||transformState.nodeId!==node.id)return;
  $('transformBody').replaceChildren(make('div','transformnote','Public profile lookup unavailable: '+String(err.message||err)));
  $('commitTransform').disabled=true;$('transformFallback').hidden=true;
 }
}
$('atlasSocialForm').addEventListener('submit',ev=>{
 ev.preventDefault();try{const n=socialFindOrAdd(socialUsername.value);const provider=socialPlatform.value;
 socialClose();select('node',n.id);void socialInspect(n,provider)}catch(err){toast(err.message)}
});
// Retain existing inspector actions and add a platform-specific lookup.
const socialPreviousRenderDetails=renderDetails;
renderDetails=function(){
 socialPreviousRenderDetails();
 const n=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
 if(!n||n.type!=='Username')return;
 const actions=make('div','actionrow atlas-social-inline');
 for(const [platform,label] of [['github','Inspect GitHub'],['gitlab','Inspect GitLab']]){
  const b=make('button','button',label);b.type='button';b.onclick=()=>void socialInspect(n,platform);actions.append(b);
 }
 $('details').append(actions);
};
const socialResearchMenu=opsMenuRefs.find(item=>item.button.textContent==='Research');
if(socialResearchMenu){
 const item=document.createElement('button');item.type='button';item.className='atlas-menu-item';item.setAttribute('role','menuitem');
 item.append(make('span','','Social Intelligence'),make('small','','GitHub / GitLab'));
 item.onclick=()=>{opsCloseMenus();socialOpen('github',selected?.kind==='node'&&project.nodes.find(n=>n.id===selected.id)?.type==='Username'?project.nodes.find(n=>n.id===selected.id).label:'')};
 socialResearchMenu.popup.append(item);
}
opsCompletions.push('social github','social gitlab','social inspect');
const socialPreviousOpsExecute=opsExecute;
opsExecute=async function(raw){
 const tokens=opsTokens(String(raw||'').trim());
 if((tokens[0]||'').toLowerCase()!=='social'){
  await socialPreviousOpsExecute(raw);
  if((tokens[0]||'').toLowerCase()==='help')opsPrint('SOCIAL\n  social github <username>    Look up an exact public GitHub profile\n  social gitlab <username>    Look up an exact public GitLab profile\n  social inspect [github|gitlab]    Inspect selected Username');
  return;
 }
 opsPrint('atlas > '+String(raw||'').trim(),'prompt');
 const action=(tokens[1]||'').toLowerCase();
 if(action==='inspect'){
  const n=selected?.kind==='node'?project.nodes.find(v=>v.id===selected.id):null;
  if(!n||n.type!=='Username')return opsPrint('Select a Username entity first','error');
  await socialInspect(n,(tokens[2]||'github').toLowerCase());return opsPrint('Public profile review opened','success');
 }
 if(['github','gitlab'].includes(action)&&tokens[2]){
  try{const n=socialFindOrAdd(tokens[2]);select('node',n.id);
  await socialInspect(n,action);return opsPrint('Review public profile before import','success');
  }catch(err){return opsPrint(String(err.message||err),'error')}
 }
 opsPrint('Usage: social github <username> | social gitlab <username> | social inspect [provider]','error');
};
