// Atlas v0.28.2 — reviewed public, optional-key, and infrastructure intelligence.
// Uses the existing analyst-review dialog and graph import; never auto-commits findings.
const sourceOverlay=document.createElement('div');
sourceOverlay.className='atlas-sources-backdrop';
sourceOverlay.hidden=true;
sourceOverlay.innerHTML=`<form class="atlas-sources-dialog" id="atlasSourceForm" role="dialog" aria-modal="true" aria-labelledby="atlasSourceHeading">
<div class="atlas-sources-header"><div><span class="atlas-sources-eyebrow">ATLAS / DATA INTELLIGENCE</span><h2 id="atlasSourceHeading">Enrich an entity</h2></div><button type="button" id="atlasSourceClose" aria-label="Close enrichment">×</button></div>
<p class="atlas-sources-description">Query existing public records via enabled providers. No active scanning or automatic identity attribution. Review every candidate before graph import.</p>
<label for="atlasSourceProvider">Intelligence source</label>
<select id="atlasSourceProvider"><option value="ripestat">RIPEstat — IP / ASN</option><option value="gleif">GLEIF — Legal entities</option><option value="bluesky">Bluesky — Public profiles</option><option value="mastodon">Mastodon — Public profiles</option>
<option value="rdap">RDAP — Domain registration (free)</option>
<option value="otx">AlienVault OTX — IP / Domain reports (free key)</option>
<option value="abuseipdb">AbuseIPDB — Public IP reputation (free key)</option>
<option value="hunter">Hunter — Professional emails (credits)</option>
<option value="twilio">Twilio Lookup — Phone validation</option>
<option value="virustotal">VirusTotal — Domain metadata</option>
<option value="urlscan">urlscan.io — Public scan archive</option></select>
<label for="atlasSourceValue">Exact lookup value</label>
<input id="atlasSourceValue" required maxlength="130" autocomplete="off" spellcheck="false" placeholder="8.8.8.8 / AS3333" />
<div class="atlas-sources-hint" id="atlasSourceHint">Uses public routing data. Registration, routing and identity are different claims.</div>
<label class="atlas-sources-paid" id="atlasSourcePaidRow" hidden><input type="checkbox" id="atlasSourcePaid" /> <span id="atlasSourcePaidText">I explicitly authorize a credit-using provider lookup.</span></label>
<div class="atlas-sources-actions"><button type="button" id="atlasSourceCancel">Cancel</button><button type="submit" class="primary">Review public findings</button></div></form>`;
document.body.append(sourceOverlay);
const srcProvider=$('atlasSourceProvider'),srcValue=$('atlasSourceValue'),srcHint=$('atlasSourceHint');
const srcPaidRow=$('atlasSourcePaidRow'),srcPaid=$('atlasSourcePaid'),srcPaidText=$('atlasSourcePaidText');
const SOURCE_OPTIONAL=new Set(['hunter','twilio','virustotal','urlscan']);
const SOURCE_INFRA=new Set(['otx','abuseipdb','rdap']);
const SOURCE_API_KEY=new Set(['otx','abuseipdb']);
const SOURCE_HINTS={
 ripestat:['8.8.8.8 / AS3333','RIPE routing data. ASN or shared IP ≠ operator identity.'],
 rdap:['example.org','RDAP registration statuses and dates; no registrant contact harvesting.'],
 otx:['example.org or 8.8.8.8','OTX community report references. Mentions do NOT prove maliciousness or attribution.'],
 abuseipdb:['8.8.8.8','Reported abuse score and network provider for one public IP; no operator identity claim.'],
 gleif:['Example Corporation','GLEIF legal-entity name matches are candidates. Confirm LEI and jurisdiction.'],
 bluesky:['example.bsky.social','Bluesky exact handle. DID identifies the platform account, not the human operator.'],
 mastodon:['example@mastodon.social','Exact local public account on mastodon.social, mastodon.online, or hachyderm.io.'],
 hunter:['example.org','Hunter professional-email domain search may consume credits. Provider matches are unverified.'],
 twilio:['+358401234567','Basic number-range validation is free. Optional line-type intelligence uses paid Twilio credits.'],
 virustotal:['example.org','VirusTotal existing domain-report metadata only. No submissions or new scans.'],
 urlscan:['example.org','Search previously published website scans only; no fresh scan is submitted.']
};
function srcInputHint(){
 const h=SOURCE_HINTS[srcProvider.value]||SOURCE_HINTS.ripestat;
 srcValue.placeholder=h[0];srcHint.textContent=h[1];
 const provider=srcProvider.value;
 const chosen=srcProvider.selectedOptions[0];
 $('atlasSourceForm').querySelector('button[type=submit]').disabled=!!chosen?.disabled;
 if(chosen?.disabled)srcHint.textContent+=' This provider is disabled or missing server-side credentials; configure .env first.';
 srcPaidRow.hidden=!(provider==='hunter'||provider==='twilio');
 srcPaidText.textContent=provider==='hunter'?'I authorize this Hunter credit-using domain lookup.':
  'Add optional paid Twilio line-type intelligence (Basic Lookup is free).';
 if(provider!=='hunter'&&provider!=='twilio')srcPaid.checked=false;
}
srcProvider.addEventListener('change',()=>{srcPaid.checked=false;srcInputHint()});
function srcClose(){sourceOverlay.hidden=true}
$('atlasSourceClose').onclick=srcClose;$('atlasSourceCancel').onclick=srcClose;
sourceOverlay.addEventListener('pointerdown',ev=>{if(ev.target===sourceOverlay)srcClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!sourceOverlay.hidden){srcClose();ev.stopImmediatePropagation()}},true);
async function srcOpen(provider='ripestat',value=''){
 srcProvider.value=SOURCE_HINTS[provider]?provider:'ripestat';srcValue.value=value||'';srcPaid.checked=false;srcInputHint();sourceOverlay.hidden=false;srcValue.focus();
 try{const catalog=await api('/api/connectors');for(const opt of srcProvider.options){const spec=(catalog.connectors||[]).find(c=>c.id===opt.value);opt.disabled=!!spec&&(!spec.enabled||!spec.configured);if(spec&&!spec.configured)opt.title='Configure this API key in your Atlas .env first'}if(srcProvider.selectedOptions[0]?.disabled){
   if(!SOURCE_OPTIONAL.has(provider)&&!SOURCE_API_KEY.has(provider)){const valid=[...srcProvider.options].find(o=>!o.disabled);if(valid)srcProvider.value=valid.value;}
   srcInputHint();
  }}
 catch(_){/* Server enforces enabled/disabled providers even if catalog unavailable. */}
}
function srcEntityType(provider,value){return provider==='ripestat'?(value.toUpperCase().startsWith('AS')?'Dataset':'IP Address'):provider==='otx'?(value.includes(':')||/^[0-9.]+$/.test(value)?'IP Address':'Domain'):provider==='abuseipdb'?'IP Address':provider==='gleif'?'Organization':provider==='rdap'||provider==='hunter'||provider==='virustotal'||provider==='urlscan'?'Domain':provider==='twilio'?'Phone':'Username'}
function srcFindOrAdd(provider,raw){
 const value=raw.trim();if(!value||value.length>130)throw Error('Enter an exact public lookup value');
 const type=srcEntityType(provider,value);
 let node=project.nodes.find(n=>n.type===type&&n.label.toLowerCase()===value.toLowerCase());if(node)return node;
 if(project.nodes.length>=2000)throw Error('Entity limit reached');
 // Explicitly created user-entered research lead: never equate it with another person/account.
 node={id:generateId('n'),type,label:value,x:(Math.random()-.5)*320,y:(Math.random()-.5)*230,
  description:'Analyst-entered lookup lead; not an independently verified identity or entity match.',
  citation:'Analyst-entered research lead',url:'',externalId:''};
 project.nodes.push(node);refresh();return node;
}
async function srcInspect(node,provider,allowPaid=false){
 if(!node)return toast('Select a compatible entity');
 transformState={provider:provider.toUpperCase(),nodeId:node.id,rows:[],kind:'source-enrichment'};
 showTransform('Public source — '+provider.toUpperCase(),
   'Read-only provider query. Review cited findings before importing. Optional providers may log queried identifiers.');
 $('transformBody').append(make('p','subtle','Requesting public source metadata…'));
 try{
  const optional=SOURCE_OPTIONAL.has(provider);
  const payload={provider,value:node.label};
  if(optional)payload.allow_paid=!!allowPaid;
  const response=await api(optional?'/api/transforms/optional-intelligence':SOURCE_INFRA.has(provider)?'/api/transforms/infrastructure':'/api/transforms/intelligence',
    {method:'POST',body:JSON.stringify(payload)});
  if(transformState?.kind!=='source-enrichment'||transformState.nodeId!==node.id)return;
  transformState.provider=response.provider;
  showTransformRows(response.findings||[],response.notice||'');
  const m=response.metadata||{};
  const summary=[`Provider: ${response.provider} · Status: ${response.status}`,
    m.handle?`Account handle: ${m.handle}`:'',m.did?`Bluesky DID: ${m.did}`:'',
    m.displayName?`Public display name (self-declared): ${m.displayName}`:'',
    m.paidLookup?'Credit-using lookup — administrator opt-in and user confirmation required':'',
    m.lastDnsDate?`Last observed DNS date: ${m.lastDnsDate}`:'',
    m.checkedAt?`Checked (UTC): ${m.checkedAt}`:'',
    Number.isInteger(m.pulseCount)?`OTX community pulses mentioning indicator: ${m.pulseCount}`:'',
    Number.isInteger(m.abuseConfidenceScore)?`AbuseIPDB community confidence score: ${m.abuseConfidenceScore}/100`:'',
    Number.isInteger(m.totalReports)?`Abuse reports in ${m.maxAgeInDays} days: ${m.totalReports}`:'',
    m.lastReportedAt?`Last reported: ${m.lastReportedAt}`:'',
    m.isp?`Reported network provider (not actor attribution): ${m.isp}`:'',
    m.registeredAt?`RDAP registration: ${m.registeredAt}`:'',
    m.expiresAt?`RDAP expiration: ${m.expiresAt}`:'',
    m.lastChangedAt?`RDAP last changed: ${m.lastChangedAt}`:'',
    Array.isArray(m.rdapStatus)&&m.rdapStatus.length?`RDAP statuses: ${m.rdapStatus.join(', ')}`:'',
    'A public record does not establish real-world identity or control.'].filter(Boolean).join('\n');
  $('transformBody').prepend(make('div','atlas-sources-result',summary));$('transformFallback').hidden=true;
 }catch(err){
  if(transformState?.kind!=='source-enrichment'||transformState.nodeId!==node.id)return;
  $('transformBody').replaceChildren(make('div','transformnote','Public source unavailable: '+String(err.message||err)));
  $('commitTransform').disabled=true;$('transformFallback').hidden=true;
 }
}
$('atlasSourceForm').addEventListener('submit',ev=>{
 ev.preventDefault();try{const provider=srcProvider.value,node=srcFindOrAdd(provider,srcValue.value);
 srcClose();select('node',node.id);void srcInspect(node,provider,srcPaid.checked)}catch(err){toast(err.message)}
});
const srcPreviousRenderDetails=renderDetails;
renderDetails=function(){
 srcPreviousRenderDetails();const node=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
 if(!node)return;
 const options=node.type==='Username'?['bluesky','mastodon']:
  node.type==='Organization'?['gleif']:
  node.type==='Domain'?['rdap','otx','hunter','virustotal','urlscan']:
  node.type==='Phone'?['twilio']:
  node.type==='IP Address'?['ripestat','otx','abuseipdb']:node.type==='Dataset'&&/^AS[0-9]+$/i.test(node.label)?['ripestat']:[];
 if(!options.length)return;
 const wrap=make('div','actionrow atlas-sources-inline');
 for(const provider of options){const b=make('button','button','Enrich · '+provider);b.type='button';
  b.onclick=()=>{if(provider==='hunter'||SOURCE_API_KEY.has(provider))void srcOpen(provider,node.label);else void srcInspect(node,provider)};wrap.append(b)}$('details').append(wrap);
};
const srcResearch=opsMenuRefs.find(v=>v.button.textContent==='Research');
if(srcResearch){const item=document.createElement('button');item.type='button';item.className='atlas-menu-item';item.setAttribute('role','menuitem');
 item.append(make('span','','Intelligence Sources'),make('small','','IP / Domains / Routing / Entities / Profiles / Archives'));
 item.onclick=()=>{opsCloseMenus();const n=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
 let provider=n?.type==='Organization'?'gleif':n?.type==='Username'?'bluesky':'ripestat';void srcOpen(provider,n?.label||'')};srcResearch.popup.append(item)}
opsCompletions.push('enrich open','enrich ripestat','enrich rdap','enrich otx','enrich abuseipdb','enrich gleif','enrich bluesky','enrich mastodon','enrich hunter','enrich twilio','enrich virustotal','enrich urlscan');
const srcPreviousOpsExecute=opsExecute;
opsExecute=async function(raw){const tokens=opsTokens(String(raw||'').trim());if((tokens[0]||'').toLowerCase()!=='enrich'){
 await srcPreviousOpsExecute(raw);if((tokens[0]||'').toLowerCase()==='help')opsPrint('ENRICH\n  enrich open\n  enrich ripestat <public IP|AS123>\n  enrich rdap <domain>\n  enrich otx <public IP|domain> (free API key)\n  enrich abuseipdb <public IP> (free API key)\n  enrich gleif <legal organization name>\n  enrich bluesky <handle.bsky.social>\n  enrich mastodon <user@mastodon.social>\n  enrich hunter <company-domain> (confirmation)\n  enrich twilio <+E164>\n  enrich virustotal <domain>\n  enrich urlscan <domain>');return}
 opsPrint('atlas > '+String(raw||'').trim(),'prompt');const provider=(tokens[1]||'').toLowerCase();
 if(provider==='open'){void srcOpen();return opsPrint('Opened Intelligence Sources','success')}
 if(SOURCE_HINTS[provider]&&tokens.slice(2).length){try{if(provider==='hunter'||SOURCE_API_KEY.has(provider)){void srcOpen(provider,tokens.slice(2).join(' '));return opsPrint('Opened configured provider dialog; credentials remain server-side','success')}const node=srcFindOrAdd(provider,tokens.slice(2).join(' '));select('node',node.id);
  await srcInspect(node,provider);return opsPrint('Review public-source findings before import','success')}
  catch(err){return opsPrint(String(err.message||err),'error')}}
 opsPrint('Usage: enrich open | enrich <ripestat|rdap|otx|abuseipdb|gleif|bluesky|mastodon|hunter|twilio|virustotal|urlscan> <exact value>','error')
};
