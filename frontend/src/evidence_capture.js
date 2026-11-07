// Atlas v0.31.1 — Evidence Vault: manually supplied, hash-verified original bytes.
// Atlas deliberately does NOT fetch external URLs or execute imported HTML.
const evOverlay=document.createElement('div');
evOverlay.id='atlasEvidenceVault';evOverlay.className='atlas-vault-backdrop';evOverlay.hidden=true;
evOverlay.innerHTML=`<section class="atlas-vault-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasVaultTitle">
 <header class="atlas-vault-header"><div><small>ATLAS / SOURCE PRESERVATION</small><h2 id="atlasVaultTitle">Evidence Vault</h2></div><button id="atlasVaultClose" type="button" aria-label="Close Evidence Vault">×</button></header>
 <p class="fineprint">Preserve analyst-supplied page text, original HTML, or a PNG/JPEG screenshot. Source URLs are metadata and are <strong>never fetched</strong> by Atlas. Captured bytes are retained in the investigation database and checked with SHA-256. This does not independently establish source authenticity or trusted collection time.</p>
 <div class="atlas-vault-grid">
 <label>Capture title<input id="atlasVaultName" class="input" maxlength="160" placeholder="e.g. Public register page, 7 Nov" /></label>
 <label>Source URL (reference only)<input id="atlasVaultUrl" class="input" maxlength="1000" placeholder="https://example.org/page" /></label>
 <label>Registered case source (optional)<select class="input" id="atlasVaultSource"></select></label>
 <label>Linked saved entity (optional)<select class="input" id="atlasVaultEntity"></select></label>
 <label>Evidence type<select class="input" id="atlasVaultType"><option value="text/plain">Page text (UTF-8)</option><option value="text/html">Original HTML (UTF-8)</option><option value="image/png">PNG screenshot</option><option value="image/jpeg">JPEG screenshot</option></select></label>
 <label>Observed / published date (optional)<input id="atlasVaultObserved" class="input" maxlength="50" placeholder="2026-11-07" /></label>
 <label>Collection method<select class="input" id="atlasVaultMethod"><option value="analyst_paste">Pasted text / HTML</option><option value="analyst_upload">Uploaded original file</option></select></label>
 <label class="atlas-vault-full" id="atlasVaultTextWrap">Text or HTML to preserve<textarea id="atlasVaultText" class="input" rows="5" maxlength="524288" placeholder="Paste the exact text or HTML you want to preserve"></textarea></label>
 <label class="atlas-vault-full" id="atlasVaultFileWrap" hidden>Local evidence file<input id="atlasVaultFile" class="input" type="file" accept=".txt,.html,.png,.jpg,.jpeg,text/plain,text/html,image/png,image/jpeg" /></label>
 <label class="atlas-vault-full">Citation / publication details<input id="atlasVaultCitation" class="input" maxlength="600" placeholder="Publisher, page title, author, access details" /></label>
 <label class="atlas-vault-full">Analyst context / limitations<textarea id="atlasVaultNotes" class="input" rows="2" maxlength="1200" placeholder="What this material does and does not establish"></textarea></label>
 </div>
 <p class="fineprint">Limits: text/HTML 512 KiB; screenshot 2 MiB; 50 captures per case. Only a saved, authorized editor can add material. Original evidence cannot be edited through Atlas.</p>
 <div class="atlas-vault-actions"><button id="atlasVaultSave" class="button primary" type="button">Preserve evidence</button><button id="atlasVaultManifest" class="button quiet" type="button">Export SHA-256 manifest</button><button id="atlasVaultRefresh" class="button quiet" type="button">Refresh</button></div>
 <p id="atlasVaultMessage" role="status" aria-live="polite"></p>
 <h3>Preserved items</h3><div id="atlasVaultList" class="atlas-vault-list"></div>
 </section>`;
document.body.append(evOverlay);
const ev=id=>document.getElementById(id);
let evEpoch=0,evBusy=false;
function evMsg(v){ev('atlasVaultMessage').textContent=v||''}
function evClose(){evOverlay.hidden=true;evEpoch++}
ev('atlasVaultClose').onclick=evClose;
evOverlay.addEventListener('pointerdown',e=>{if(e.target===evOverlay)evClose()});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!evOverlay.hidden){evClose();e.stopImmediatePropagation()}},true);
function evFormat(){
 const type=ev('atlasVaultType').value, method=ev('atlasVaultMethod').value;
 if(type.startsWith('image/')){ev('atlasVaultMethod').value='analyst_upload';ev('atlasVaultMethod').disabled=true}
 else ev('atlasVaultMethod').disabled=false;
 const upload=type.startsWith('image/')||ev('atlasVaultMethod').value==='analyst_upload';
 ev('atlasVaultTextWrap').hidden=upload;ev('atlasVaultFileWrap').hidden=!upload;
 ev('atlasVaultFile').accept=type==='image/png'?'.png,image/png':type==='image/jpeg'?'.jpg,.jpeg,image/jpeg':type==='text/html'?'.html,text/html':'.txt,text/plain';
}
ev('atlasVaultType').onchange=evFormat;ev('atlasVaultMethod').onchange=evFormat;
function evUrl(s=''){return `/api/projects/${encodeURIComponent(activeProjectId)}/evidence-captures${s}`}
function evDownloadBlob(blob,name){const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000)}
async function evReadBlob(blob){return await new Promise((resolve,reject)=>{
 const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);
 reader.onerror=()=>reject(Error('Could not read the selected file'));reader.readAsDataURL(blob);
})}
async function evSave(){
 if(evBusy||!activeProjectId)return;
 const pid=activeProjectId,epoch=evEpoch,mediaType=ev('atlasVaultType').value;
 const upload=ev('atlasVaultMethod').value==='analyst_upload';
 const file=ev('atlasVaultFile').files?.[0];
 if(upload&&!file){evMsg('Choose a local file to preserve.');return}
 const blob=upload?file:new Blob([ev('atlasVaultText').value],{type:mediaType});
 const limit=mediaType.startsWith('image/')?2*1024*1024:512*1024;
 if(!blob.size||blob.size>limit){evMsg(`Evidence file must contain 1–${limit} bytes.`);return}
 evBusy=true;ev('atlasVaultSave').disabled=true;evMsg('Preserving original bytes and metadata…');
 try{
  await settleWrites();
  if(pid!==activeProjectId||epoch!==evEpoch)return;
  const contentBase64=await evReadBlob(blob);
  const row=await api(evUrl(),{method:'POST',body:JSON.stringify({
   projectVersion:serverVersion,title:ev('atlasVaultName').value.trim(),sourceUrl:ev('atlasVaultUrl').value.trim(),
   sourceId:ev('atlasVaultSource').value,entityIds:ev('atlasVaultEntity').value?[ev('atlasVaultEntity').value]:[],
   observedAt:ev('atlasVaultObserved').value.trim(),mediaType,collectionMethod:upload?'analyst_upload':'analyst_paste',filename:upload?file.name:'',
   citation:ev('atlasVaultCitation').value.trim(),notes:ev('atlasVaultNotes').value.trim(),
   contentBase64,
  })});
  if(pid!==activeProjectId||epoch!==evEpoch)return;
  ev('atlasVaultText').value='';ev('atlasVaultFile').value='';
  evMsg(`Preserved ${row.bytes} bytes · SHA-256 ${row.contentSha256}. Download or verify the captured bytes at any time.`);
  await evRefresh(false);
 }catch(err){if(epoch===evEpoch)evMsg('Capture failed: '+err.message)}
 finally{evBusy=false;ev('atlasVaultSave').disabled=false}
}
async function evFetchFile(row){
 const path=evUrl(`/${encodeURIComponent(row.id)}/content`);
 const response=await fetch(path,{credentials:'same-origin',headers:{
   ...(atlasAccessMode!=='users'&&atlasToken?{Authorization:'Bearer '+atlasToken}:{})
 }});
 if(!response.ok){let err=await response.json().catch(()=>({}));throw Error(err.detail||`Download failed: HTTP ${response.status}`)}
 const ext={'text/plain':'txt','text/html':'html','image/png':'png','image/jpeg':'jpg'}[row.mediaType];
 evDownloadBlob(await response.blob(),`atlas-evidence-${row.id}.${ext}`);
}
async function evRefresh(showMessage=true){
 const pid=activeProjectId,epoch=evEpoch,target=ev('atlasVaultList');
 if(!pid)return;
 target.replaceChildren();if(showMessage)evMsg('Loading preserved evidence…');
 try{
  const rows=await api(evUrl());
  if(pid!==activeProjectId||epoch!==evEpoch)return;
  if(!rows.length)target.append(make('p','fineprint','No preserved source material yet.'));
  for(const row of rows){
   const card=make('article','atlas-vault-item'),title=make('strong','',row.title),
     meta=make('small','',`${row.mediaType} · ${row.bytes} bytes · ${row.capturedAt} · ${row.collectionMethod}`),
     digest=make('code','',`SHA-256: ${row.contentSha256}`),link=make('p','fineprint',row.sourceUrl||'No external URL recorded'),
     refs=make('small','',`Captured entity: ${row.entityRefs.map(r=>r.label+' ('+r.type+')').join(', ')||'none'} · Registered source ID: ${row.sourceId||'none'}`),
     actions=make('div','atlas-vault-item-actions');
   for(const [label,callback] of [
    ['Verify SHA-256',async()=>{const result=await api(evUrl(`/${encodeURIComponent(row.id)}/verify`));evMsg(result.verified?`Verified ${row.id}: stored bytes and metadata match their SHA-256 records`:`INTEGRITY FAILURE for ${row.id}: original bytes or metadata have changed`)}],
    ['Download original',()=>evFetchFile(row)],
   ]){const btn=make('button','button quiet',label);btn.type='button';btn.onclick=()=>void Promise.resolve().then(callback).catch(err=>evMsg(err.message));actions.append(btn)}
   card.append(title,meta,digest,link,refs,actions);target.append(card);
  }
  if(showMessage)evMsg(`${rows.length} preserved item(s). Source capture does not independently authenticate a publisher.`);
 }catch(err){if(epoch===evEpoch)evMsg('Unable to list captured evidence: '+err.message)}
}
async function evOpen(){
 if(!serverReady||!activeProjectId){toast('Open a saved investigation first');return}
 evEpoch++;const pid=activeProjectId,epoch=evEpoch;
 evOverlay.hidden=false;evMsg('Loading registered sources…');
 ev('atlasVaultName').value='';ev('atlasVaultUrl').value='';ev('atlasVaultText').value='';ev('atlasVaultFile').value='';
 ev('atlasVaultCitation').value='';ev('atlasVaultNotes').value='';ev('atlasVaultObserved').value='';
 ev('atlasVaultType').value='text/plain';ev('atlasVaultMethod').value='analyst_paste';evFormat();
 const entities=ev('atlasVaultEntity');entities.replaceChildren(new Option('No entity link',''));
 for(const node of project.nodes)entities.add(new Option(`${node.label} · ${node.type}`,node.id));
 if(selected?.kind==='node')entities.value=selected.id;
 const sources=ev('atlasVaultSource');sources.replaceChildren(new Option('No registered source link',''));
 try{
  const rows=await api(`/api/projects/${encodeURIComponent(pid)}/sources`);
  if(epoch!==evEpoch||pid!==activeProjectId)return;
  for(const row of rows)sources.add(new Option(row.title,row.id));
  await evRefresh();
 }catch(err){if(epoch===evEpoch)evMsg('Cannot load source register: '+err.message)}
}
ev('atlasVaultSave').onclick=()=>void evSave();ev('atlasVaultRefresh').onclick=()=>void evRefresh();
ev('atlasVaultManifest').onclick=async()=>{try{
 const data=await api(evUrl('/manifest'));
 evDownloadBlob(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),`atlas-evidence-manifest-${activeProjectId}.json`);
 evMsg(`Exported ${data.count} capture references · manifest SHA-256 ${data.manifestSha256}`);
 }catch(err){evMsg(err.message)}};
const evCasesMenu=opsMenuRefs.find(item=>item.button.textContent==='Cases');
if(evCasesMenu){const button=make('button','atlas-menu-item','Evidence Vault · preserved sources');button.type='button';
 button.setAttribute('role','menuitem');button.onclick=()=>{evCasesMenu.popup.hidden=true;void evOpen()};
 evCasesMenu.popup.append(button)}
