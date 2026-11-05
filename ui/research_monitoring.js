// Atlas v0.20: read-only public record monitoring + persistent in-app notifications.
const monOverlay=document.createElement('div');monOverlay.hidden=true;monOverlay.className='atlas-mon-overlay';
monOverlay.innerHTML='<section class="atlas-mon-dialog" role="dialog" aria-modal="true" aria-labelledby="monTitle"><header class="atlas-mon-head"><div><strong id="monTitle">RESEARCH MONITORING</strong><small>Scheduled public records · Source-linked differences · No automatic graph edits</small></div><button class="atlas-mon-btn" id="monClose" type="button">Close ✕</button></header><nav class="atlas-mon-tabs" id="monTabs"></nav><main class="atlas-mon-body" id="monBody"></main><footer class="atlas-mon-footer"><span>ATLAS / MONITORING · PUBLIC APIs ONLY</span><span id="monStatus" role="status">Ready</span></footer></section>';
document.body.append(monOverlay);
const monBody=document.getElementById('monBody'),monTabs=document.getElementById('monTabs'),monStatus=document.getElementById('monStatus');
const monE=(tag,cls='',text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=String(text);return el};
const monB=(text,fn,kind='')=>{const b=monE('button','atlas-mon-btn '+kind,text);b.type='button';b.onclick=fn;return b};
const monPath=(sub='')=>`/api/projects/${encodeURIComponent(activeProjectId)}/${sub}`;
let monTab='monitors',monData={monitors:[],notifications:[],catalog:null},monHistoryId=null,monEpoch=0;
const monSay=text=>{monStatus.textContent=String(text)};
function monClose(){monOverlay.hidden=true;monEpoch++}
document.getElementById('monClose').onclick=monClose;
monOverlay.addEventListener('pointerdown',e=>{if(e.target===monOverlay)monClose()});
function monSelect(label,values){const holder=monE('label');holder.append(monE('span','',label));const sel=document.createElement('select');for(const [value,txt] of values){const opt=monE('option','',txt);opt.value=value;sel.append(opt)}holder.append(sel);return [holder,sel]}
async function monOpen(tab='monitors'){
 if(!activeProjectId){toast('Open an investigation first');return}
 monTab=tab;monHistoryId=null;monOverlay.hidden=false;await monRefresh();
}
async function monRefresh(){const epoch=++monEpoch;monSay('Loading monitoring data…');try{
 await settleWrites();
 const [catalog,monitors,notifications]=await Promise.all([
  api('/api/monitoring/catalog'),api(monPath('monitors')),api(monPath('monitor-notifications'))]);
 if(epoch!==monEpoch||monOverlay.hidden)return;
 monData={catalog,monitors,notifications};await monDraw();
 monSay(catalog.scheduledEnabled?'Scheduling enabled · checked on server':'Automatic scheduling disabled · manual checks available');
 }catch(err){if(epoch!==monEpoch)return;monBody.replaceChildren(monE('p','atlas-mon-error',err.message));monSay('Monitoring unavailable')}
}
async function monDraw(){monTabs.replaceChildren();for(const [id,name] of [['monitors','Monitors'],['notifications','Changes & notifications'],['history','Check history']]){
 const b=monE('button',monTab===id?'active':'',name);b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(monTab===id));b.onclick=()=>{monTab=id;void monDraw()};monTabs.append(b)
 }monBody.replaceChildren();if(monTab==='monitors')monDrawMonitors();else if(monTab==='notifications')monDrawNotifications();else await monDrawHistory();
}
function monDrawMonitors(){const data=monData,summary=monE('div','atlas-mon-summary');
 for(const value of [data.monitors.length+' monitor(s) configured',data.notifications.filter(x=>!x.read).length+' unread changes',data.catalog.scheduledEnabled?'Automatic checks ON':'Automatic checks OFF'])summary.append(monE('span','',value));monBody.append(summary);
 monBody.append(monE('p','',data.catalog.notice+' Monitoring is read-only: review all changes before editing graph relationships.'));
 const domain=project.nodes.filter(n=>n.type==='Domain'),usernames=project.nodes.filter(n=>n.type==='Username'),candidate=domain.concat(usernames);
 if(candidate.length){const form=monE('div','atlas-mon-toolbar');const [eW,eS]=monSelect('Saved entity',candidate.map(n=>[n.id,n.label+' · '+n.type]));const [kW,kS]=monSelect('Public provider',[]);const [iW,iS]=monSelect('Check interval',[[60,'1 hour'],[360,'6 hours'],[1440,'24 hours'],[10080,'7 days']]);iS.value='1440';
 const syncKinds=()=>{kS.replaceChildren();const node=project.nodes.find(n=>n.id===eS.value);for(const k of data.catalog.providers.filter(x=>x.entityType===node?.type)){const o=monE('option','',k.label);o.value=k.id;kS.append(o)}};
 eS.onchange=syncKinds;syncKinds();const create=monB('Create monitor',async()=>{try{await settleWrites();await api(monPath('monitors'),{method:'POST',body:JSON.stringify({entityId:eS.value,kind:kS.value,intervalMinutes:Number(iS.value),projectVersion:serverVersion})});await monRefresh()}catch(err){monSay('Create failed: '+err.message)}},'primary');form.append(eW,kW,iW,create);monBody.append(form)
 }else monBody.append(monE('p','atlas-mon-empty','Add a Domain or Username entity to configure a public-source monitor.'));
 if(!data.monitors.length){monBody.append(monE('p','atlas-mon-empty','No monitors configured. Create one above.'));return}
 for(const row of data.monitors){const node=project.nodes.find(n=>n.id===row.entityId),card=monE('div','atlas-mon-row'),left=monE('div');left.append(monE('strong','',`${node?.label||row.entityId} · ${row.kind}`),monE('small','',`${row.enabled?'Enabled':'Paused'} · ${row.status} · every ${row.intervalMinutes} min · Last: ${row.lastCheckedAt||'not checked'}`));
 if(row.lastError)left.append(monE('small','atlas-mon-error',row.lastError));const actions=monE('div','atlas-mon-actions');actions.append(monB('Check now',async()=>{monSay('Contacting public provider…');try{const answer=await api(monPath('monitors/'+encodeURIComponent(row.id)+'/run'),{method:'POST'});await monRefresh();monSay('Check completed: '+answer.status)}catch(err){monSay('Check: '+err.message)}}));actions.append(monB(row.enabled?'Pause':'Resume',async()=>{try{await api(monPath('monitors/'+encodeURIComponent(row.id)+'/state'),{method:'POST',body:JSON.stringify({enabled:!row.enabled})});await monRefresh()}catch(err){monSay(err.message)}}));actions.append(monB('History',()=>{monHistoryId=row.id;monTab='history';void monDraw()}));actions.append(monB('Remove…',async()=>{if(!confirm('Remove this monitor, including its check history and notifications?'))return;try{await api(monPath('monitors/'+encodeURIComponent(row.id)),{method:'DELETE'});await monRefresh()}catch(err){monSay(err.message)}},'danger'));card.append(left,actions);monBody.append(card)}
}
function monDrawNotifications(){const rows=monData.notifications;monBody.append(monE('h3','','Recorded changes requiring analyst review'));
 monBody.append(monE('p','','A change means a public provider returned different records. It does not establish ownership, malicious activity or identity. Nothing is automatically imported into the graph.'));
 if(!rows.length)monBody.append(monE('p','atlas-mon-empty','No changes recorded yet. The first successful check creates a baseline, not an alert.'));
 for(const row of rows){const card=monE('div','atlas-mon-row'),left=monE('div');left.append(monE('strong','',`${row.read?'Reviewed':'● New'} · ${row.title}`),monE('small','',row.createdAt));const a=monE('div','atlas-mon-actions');a.append(monB('View change',()=>{monHistoryId=row.monitorId;monTab='history';void monDraw()}));if(!row.read)a.append(monB('Mark read',async()=>{try{await api(monPath('monitor-notifications/'+encodeURIComponent(row.id)+'/read'),{method:'POST'});await monRefresh()}catch(e){monSay(e.message)}}));card.append(left,a);monBody.append(card)}
}
async function monDrawHistory(){const toolbar=monE('div','atlas-mon-toolbar');const [w,select]=monSelect('Monitor',monData.monitors.map(m=>[m.id,(project.nodes.find(n=>n.id===m.entityId)?.label||m.entityId)+' · '+m.kind]));if(monHistoryId)select.value=monHistoryId;else monHistoryId=select.value;select.onchange=()=>{monHistoryId=select.value;void monDraw()};toolbar.append(w);monBody.append(toolbar);
 if(!monHistoryId){monBody.append(monE('p','atlas-mon-empty','Create a monitor to see historical checks.'));return}try{const id=monHistoryId;const rows=await api(monPath('monitors/'+encodeURIComponent(id)+'/history'));if(monTab!=='history'||monHistoryId!==id)return;if(!rows.length)monBody.append(monE('p','atlas-mon-empty','No checks yet. Run the first check to record a baseline.'));
 for(const entry of rows){const box=monE('div','atlas-mon-row'),left=monE('div');left.append(monE('strong','',`${entry.status.toUpperCase()} · ${entry.checkedAt}`));if(entry.error)left.append(monE('small','atlas-mon-error',entry.error));else if(entry.status==='changed')left.append(monE('pre','atlas-mon-diff',JSON.stringify(entry.change,null,2)));else left.append(monE('small','',entry.baseline?'First successful observation — baseline stored':'No provider record changes observed'));
 if(entry.sourceUrl){try{const url=new URL(entry.sourceUrl);if(url.protocol==='https:'){const link=monE('a','','Provider source ↗');link.href=url.href;link.rel='noopener noreferrer';link.target='_blank';left.append(link)}}catch{}}box.append(left);monBody.append(box)}
 }catch(err){monBody.append(monE('p','atlas-mon-error',err.message))}
}
opsMenu('Monitoring', [['Research monitors',()=>void monOpen('monitors'),''],['Change notifications',()=>void monOpen('notifications'),''],['Check history',()=>void monOpen('history'),'']]);
const monExecuteOriginal=opsExecute;
opsExecute=async function(raw){const parts=opsTokens(String(raw||'').trim());if((parts[0]||'').toLowerCase()!=='monitor')return monExecuteOriginal(raw);opsPrint('atlas > '+raw,'prompt');const cmd=(parts[1]||'open').toLowerCase();if(['open','list','notifications','history'].includes(cmd)){await monOpen(cmd==='notifications'?'notifications':cmd==='history'?'history':'monitors');opsPrint('Monitoring workspace opened.');return}opsPrint('Usage: monitor open | list | notifications | history','error')};
opsCompletions.push('monitor open','monitor list','monitor notifications','monitor history');
