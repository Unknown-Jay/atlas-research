// Atlas v0.28.3 — contextual, analyst-initiated transforms for existing graph entities.
// No automatic enrichment, profiling, inferred identity matching, or graph mutations.
const atlasContextMenu=document.createElement('div');
atlasContextMenu.id='atlasContextTransforms';
atlasContextMenu.className='atlas-context-transforms';
atlasContextMenu.hidden=true;
atlasContextMenu.setAttribute('role','menu');
atlasContextMenu.setAttribute('aria-label','Available evidence-review transforms');
document.body.append(atlasContextMenu);
let atlasContextSession=null;

// Keep the catalog explicit: never infer identity or a new entity type from a label.
// Server-side input validation, provider credentials, and rate limits remain authoritative.
const ATLAS_CONTEXT_CATALOG={
 Domain:[
  ['domain-chain','Domain → IP → ASN / Threat','Bounded multi-step research; evidence review before import','public'],
  ['rdap','RDAP registration','Public domain registration metadata','public'],
  ['otx','OTX threat mentions','Community references, not attribution','free-key'],
  ['virustotal','VirusTotal domain report','Existing report only; no scan','key'],
  ['urlscan','urlscan.io archive','Previously published records only','key'],
  ['hunter','Hunter professional contacts','May use paid credits; explicit confirmation','credits']
 ],
 'IP Address':[
  ['ripestat','RIPEstat routing','Routing and ASN context, not ownership','public'],
  ['otx','OTX threat mentions','Community references, not attribution','free-key'],
  ['abuseipdb','AbuseIPDB reputation','Community reports are not proof of abuse','free-key']
 ],
 Organization:[
  ['wikidata','Wikidata research','Disambiguate named entities before import','public'],
  ['gleif','GLEIF legal entities','Review legal-entity candidate identity','public']
 ],
 Person:[['wikidata','Wikidata research','Public statements, manual disambiguation','public']],
 Place:[['wikidata','Wikidata research','Public geographic and institutional records','public']],
 Event:[['wikidata','Wikidata research','Public event statements and claims','public']],
 Username:[
  ['discovery','Public username discovery','Exact public accounts and unchecked links','public'],
  ['github','GitHub public profile','Same handle does not imply same person','public'],
  ['gitlab','GitLab public profile','Same handle does not imply same person','public'],
  ['bluesky','Bluesky public profile','Public handle only; identity not established','public'],
  ['mastodon','Mastodon public profile','Public handle on supported instances','public']
 ],
 Email:[['contact','Public email context','No private mailbox or account access','public']],
 Phone:[['contact','Phone metadata','No subscriber identity or message access','public']],
 Dataset:[['ripestat','RIPEstat ASN','Routing context for an explicit ASN','public']]
};
function atlasContextCandidates(node){
 if(!node)return [];
 if(node.type==='Domain'&&!cleanDomain(node.label))return [];
 if(node.type==='Dataset'&&!/^AS[0-9]{1,10}$/i.test(node.label.trim()))return [];
 if(node.type==='Username'&&!/^[A-Za-z0-9@][A-Za-z0-9_.@-]{1,79}$/.test(node.label.trim()))return [];
 return (ATLAS_CONTEXT_CATALOG[node.type]||[]).map(([id,title,detail,access])=>({id,title,detail,access}));
}
function atlasContextClose(restoreFocus=false){
 const last=atlasContextSession;
 atlasContextSession=null;atlasContextMenu.hidden=true;atlasContextMenu.replaceChildren();
 if(restoreFocus&&last?.opener?.isConnected)last.opener.focus();
}
async function atlasContextRun(node,action){
 // The menu is an action selector, never a substitute for the review/approval UI.
 switch(action.id){
  case 'domain-chain':{
   await wfOpen();
   wfEl('wfTemplate').value='domain-infrastructure-chain';
   wfSelectNodes();
   const input=[...wfEl('wfEntities').querySelectorAll('input')].find(el=>el.value===node.id);
   if(input)input.checked=true;
   wfNote('Review the bounded workflow stages and click Run workflow to start.');
   return;
  }
  case 'wikidata':return runWikidata(node);
  case 'contact':return contactInspect(node);
  case 'discovery':{
   const username=node.label.trim().replace(/^@/,'');
   // Use the existing explicit validation form if the discovery endpoint rejects this handle.
   if(node.label.trim()===username&&/^[A-Za-z0-9][A-Za-z0-9_.-]{0,28}[A-Za-z0-9_]$/.test(username)&&!username.includes('..'))return discoveryInspect(node);
   return discoveryOpen(node.label);
  }
  case 'github':case 'gitlab':return socialInspect(node,action.id);
  default:
   if(!SOURCE_HINTS[action.id])return toast('No available transform for this entity');
   // The provider dialog checks /api/connectors and enforces consent for credit-using lookups.
   if(action.access!=='public'||action.id==='mastodon'||action.id==='bluesky')return srcOpen(action.id,node.label);
   return srcInspect(node,action.id);
 }
}
function atlasContextOpen(node,clientX,clientY,opener=null){
 const current=project.nodes.find(n=>n.id===node?.id);
 if(!current)return;
 atlasContextClose();
 if(selected?.kind!=='node'||selected.id!==current.id)select('node',current.id);
 atlasContextSession={nodeId:current.id,projectId:activeProjectId,opener};
 atlasContextMenu.replaceChildren();
 atlasContextMenu.append(make('div','atlas-context-eyebrow','ATLAS / INVESTIGATION TRANSFORMS'),
  make('div','atlas-context-title',current.label),
  make('p','atlas-context-note','Choose a read-only public lookup. Findings must be reviewed and explicitly approved before they become graph relationships.'));
 const candidates=atlasContextCandidates(current);
 if(!candidates.length){
  atlasContextMenu.append(make('p','atlas-context-empty','No compatible public transforms for this entity. For a website, extract its domain using the existing inspector action first.'));
 }
 for(const action of candidates){
  const button=make('button','atlas-context-action');button.type='button';button.setAttribute('role','menuitem');
  const body=make('span','atlas-context-action-body');body.append(make('strong','',action.title),make('small','',action.detail));
  button.append(body);
  if(action.access!=='public')button.append(make('span','atlas-context-access',action.access==='credits'?'Credit approval':action.access==='free-key'?'Free key':'API key'));
  button.onclick=()=>{
   const s=atlasContextSession;
   atlasContextClose();
   if(!s||s.projectId!==activeProjectId||!project.nodes.some(n=>n.id===s.nodeId)){
    toast('Project or entity changed. Reopen the transform menu.');return;
   }
   // Do not let an earlier menu action target a differently selected entity.
   select('node',current.id);
   void Promise.resolve(atlasContextRun(current,action)).catch(err=>toast('Transform unavailable: '+String(err.message||err)));
  };
  atlasContextMenu.append(button);
 }
 atlasContextMenu.append(make('p','atlas-context-footer','Public-source results, matching usernames, and shared infrastructure do not prove shared identity or control.'));
 atlasContextMenu.hidden=false;
 const menuWidth=Math.min(370,Math.max(250,window.innerWidth-16));
 atlasContextMenu.style.width=menuWidth+'px';
 atlasContextMenu.style.left=Math.max(8,Math.min(clientX,window.innerWidth-menuWidth-8))+'px';
 const height=atlasContextMenu.getBoundingClientRect().height;
 atlasContextMenu.style.top=Math.max(8,Math.min(clientY,window.innerHeight-height-8))+'px';
 const first=atlasContextMenu.querySelector('button');if(first)first.focus();
}
// Preserve the browser's normal context menu on empty canvas and relationship lines.
canvas.addEventListener('contextmenu',event=>{
 const node=nodeAt(point(event));
 if(!node){atlasContextClose();return;}
 event.preventDefault();
 atlasContextOpen(node,event.clientX,event.clientY,canvas);
});
document.addEventListener('pointerdown',event=>{
 if(!atlasContextMenu.hidden&&!atlasContextMenu.contains(event.target))atlasContextClose();
},true);
document.addEventListener('keydown',event=>{
 if(!atlasContextMenu.hidden&&event.key==='Escape'){
  event.preventDefault();event.stopImmediatePropagation();atlasContextClose(true);
 }
},true);
window.addEventListener('resize',()=>atlasContextClose());
// Do not dismiss on captured scroll events: the inspector and other nested
// panels may scroll while Playwright (or an actual user) reaches a menu item.
// A scroll-close handler here can remove the button during pointer interaction.
// Outside pointerdown, Escape, and viewport resize still dismiss the menu.

// Add the same menu to the selected-entity inspector for touch and keyboard use.
const atlasContextPriorDetails=renderDetails;
renderDetails=function(){
 atlasContextPriorDetails();
 const node=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
 if(!node)return;
 const wrap=make('div','actionrow atlas-context-inline');
 const button=make('button','button primary','Run entity transforms');button.type='button';
 button.setAttribute('aria-haspopup','menu');button.onclick=()=>{
  const box=button.getBoundingClientRect();atlasContextOpen(node,box.left,box.bottom+8,button);
 };
 wrap.append(button);$('details').append(wrap);
};

// Place a visible, keyboard-accessible action in the modern inspector's
// Related actions card (the luminous UI relocates ordinary #details buttons
// into a collapsed Research tools section).
const atlasContextRelatedButton=make('button','atlas-action-button','Run entity transforms');
atlasContextRelatedButton.type='button';
atlasContextRelatedButton.setAttribute('aria-haspopup','menu');
atlasContextRelatedButton.disabled=true;
atlasContextRelatedButton.onclick=()=>{
 const node=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
 if(!node)return toast('Select a graph entity first');
 const rect=atlasContextRelatedButton.getBoundingClientRect();
 atlasContextOpen(node,rect.left,rect.bottom+8,atlasContextRelatedButton);
};
atlasRelatedActions.append(atlasContextRelatedButton);
const atlasContextPreviousRenderUI=renderUI;
renderUI=function(){
 atlasContextPreviousRenderUI();
 atlasContextRelatedButton.disabled=!(selected?.kind==='node'&&project.nodes.some(n=>n.id===selected.id));
};

opsCompletions.push('transform selected');
const atlasContextPriorOpsExecute=opsExecute;
opsExecute=async function(raw){
 const tokens=opsTokens(String(raw||'').trim());
 if((tokens[0]||'').toLowerCase()==='transform'){
  opsPrint('atlas > '+String(raw||'').trim(),'prompt');
  if((tokens[1]||'').toLowerCase()==='selected'&&tokens.length===2){
   const node=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
   if(!node)return opsPrint('Select a graph entity first','error');
   atlasContextOpen(node,Math.round(window.innerWidth/2)-160,100);
   return opsPrint('Choose a public transform; results require review before import','success');
  }
  return opsPrint('Usage: transform selected','error');
 }
 await atlasContextPriorOpsExecute(raw);
 if((tokens[0]||'').toLowerCase()==='help')opsPrint('CONTEXTUAL TRANSFORMS\n  transform selected    Open applicable public lookups for selected graph entity\n  Right-click a graph entity or use its inspector action.');
};
