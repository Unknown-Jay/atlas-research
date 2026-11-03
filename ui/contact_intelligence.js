// Atlas v0.13 — explicit, reviewable contact transforms; no automatic identity matching.
const atlasContactLayer=document.createElement('div');
atlasContactLayer.className='atlas-contact-backdrop';
atlasContactLayer.hidden=true;
atlasContactLayer.innerHTML=`<form class="atlas-contact-dialog" id="atlasContactForm" role="dialog" aria-modal="true" aria-labelledby="atlasContactTitle">
<h2 id="atlasContactTitle">Contact Intelligence</h2>
<p>Investigate numbering-plan metadata or public email-domain DNS. No mailbox or social-account enumeration. Findings require review before graph import.</p>
<label for="atlasContactKind">Entity type</label><select id="atlasContactKind"><option value="Email">Email address</option><option value="Phone">Phone number</option></select>
<label for="atlasContactValue">Address / number</label><input id="atlasContactValue" required maxlength="254" autocomplete="off" placeholder="research@example.org" />
<div id="atlasContactRegionWrap" hidden><label for="atlasContactRegion">Region for numbers without +country code (optional)</label><input id="atlasContactRegion" maxlength="2" placeholder="FI" autocomplete="off" /></div>
<div class="atlas-contact-actions"><button type="button" id="atlasContactCancel">Cancel</button><button type="submit">Create / inspect</button></div></form>`;
document.body.append(atlasContactLayer);
const contactKind=$('atlasContactKind'),contactValue=$('atlasContactValue'),contactRegion=$('atlasContactRegion');
const contactRegionWrap=$('atlasContactRegionWrap');
function contactKindSync(){contactRegionWrap.hidden=contactKind.value!=='Phone';contactValue.placeholder=contactKind.value==='Phone'?'+358401234567':'research@example.org'}
contactKind.addEventListener('change',contactKindSync);
function contactOpen(kind='Email',value=''){
 contactKind.value=kind==='Phone'?'Phone':'Email';contactKindSync();contactValue.value=value;
 atlasContactLayer.hidden=false;contactValue.focus();
}
function contactClose(){atlasContactLayer.hidden=true}
$('atlasContactCancel').onclick=contactClose;
atlasContactLayer.addEventListener('pointerdown',ev=>{if(ev.target===atlasContactLayer)contactClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!atlasContactLayer.hidden){ev.preventDefault();ev.stopImmediatePropagation();contactClose()}},true);
function contactFindOrAdd(type,label){
 let n=project.nodes.find(n=>n.type===type&&n.label.toLowerCase()===label.toLowerCase());
 if(n)return n;
 if(project.nodes.length>=2000)throw Error('Project entity limit reached');
 const pos={x:Math.round((Math.random()-.5)*380),y:Math.round((Math.random()-.5)*220)};
 n={id:generateId('n'),type,label,x:pos.x,y:pos.y,description:'Analyst-entered contact lead; identity and service have not been verified.',citation:'Analyst-entered lead',url:'',externalId:''};
 project.nodes.push(n);refresh();return n;
}
function contactMetadataText(data){
 const m=data.metadata||{};
 if(data.provider==='Phone Intelligence')return [
  `E.164: ${m.e164||'—'}`,
  `Numbering region: ${m.numberingRegion||'unknown'} · +${m.countryCallingCode||'?'}`,
  `Possible length: ${m.possible?'Yes':'No'} · Valid numbering pattern: ${m.validNumberingPattern?'Yes':'No'}`,
  `Line type: ${m.lineType||'Unknown'}`,
  'Owner, service activation, location and app usage: NOT DETERMINED'
 ].join('\n');
 return [
  `Email domain: ${m.domain||'—'}`,
  `MX status: ${(m.mxStatus||'unknown').replaceAll('_',' ')}`,
  `Public MX hosts: ${(m.mxHosts||[]).join(', ')||'None observed'}`,
  'Mailbox existence and account usage: NOT CHECKED'
 ].join('\n');
}
async function contactInspect(node,region=''){
 if(!node||!['Email','Phone'].includes(node.type))return toast('Select an email or phone entity');
 transformState={provider:node.type==='Email'?'Email Intelligence':'Phone Intelligence',nodeId:node.id,rows:[],kind:'contact'};
 showTransform(node.type==='Email'?'Email Intelligence':'Phone Intelligence',
   'These transforms return candidate findings only. Confirm each relationship before importing it into the network.');
 $('transformBody').append(make('p','subtle','Inspecting data using Atlas backend…'));
 const body=node.type==='Email'?{email:node.label}:{number:node.label,region:region||null};
 try{
  const response=await api(`/api/transforms/contact/${node.type==='Email'?'email':'phone'}`,
      {method:'POST',body:JSON.stringify(body)});
  if(transformState?.nodeId!==node.id||transformState?.kind!=='contact')return;
  showTransformRows(response.findings||[],response.notice||'');
  const summary=make('div','atlas-contact-result',contactMetadataText(response));
  $('transformBody').prepend(summary);
  $('transformFallback').hidden=true;
 }catch(err){
  if(transformState?.nodeId!==node.id||transformState?.kind!=='contact')return;
  $('transformBody').replaceChildren(make('div','transformnote','Contact lookup failed: '+String(err.message||err)));
  $('commitTransform').disabled=true;$('transformFallback').hidden=true;
 }
}
$('atlasContactForm').addEventListener('submit',ev=>{
 ev.preventDefault();const type=contactKind.value,label=contactValue.value.trim(),region=contactRegion.value.trim();
 if(!label){contactValue.focus();return}
 try{const n=contactFindOrAdd(type,label);contactClose();select('node',n.id);void contactInspect(n,region)}
 catch(err){toast(err.message)}
});
// Supplement existing inspector actions without rewriting its selection or save logic.
const contactPreviousRenderDetails=renderDetails;
renderDetails=function(){
 contactPreviousRenderDetails();
 const n=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id):null;
 if(!n||!['Phone','Email'].includes(n.type))return;
 const actions=make('div','actionrow atlas-contact-inline');
 const inspect=make('button','button primary',n.type==='Phone'?'Inspect phone':'Inspect email');
 inspect.type='button';inspect.onclick=()=>void contactInspect(n);
 actions.append(inspect);$('details').append(actions);
};
// Add a genuine Research-menu action; maintain all existing menu items.
const contactResearchMenu=opsMenuRefs.find(item=>item.button.textContent==='Research');
if(contactResearchMenu){
 const item=document.createElement('button');item.type='button';item.className='atlas-menu-item';item.setAttribute('role','menuitem');
 const title=document.createElement('span');title.textContent='Contact Intelligence';
 const hint=document.createElement('small');hint.textContent='Email / phone';
 item.append(title,hint);item.onclick=()=>{opsCloseMenus();contactOpen()};
 contactResearchMenu.popup.append(item);
}
opsCompletions.push('contact email','contact phone','contact inspect');
const contactPreviousOpsExecute=opsExecute;
opsExecute=async function(raw){
 const args=opsTokens(String(raw||'').trim());
 if((args[0]||'').toLowerCase()!=='contact'){
  await contactPreviousOpsExecute(raw);
  if(args[0]==='help')opsPrint('CONTACT\n  contact email <address>\n  contact phone <+number> [region]\n  contact inspect    Inspect selected Email or Phone entity');
  return;
 }
 opsPrint('atlas > '+String(raw||'').trim(),'prompt');
 const action=(args[1]||'').toLowerCase();
 if(action==='inspect'){
  const n=selected?.kind==='node'?project.nodes.find(v=>v.id===selected.id):null;
  if(!n||!['Email','Phone'].includes(n.type))return opsPrint('Select an Email or Phone entity first','error');
  await contactInspect(n);return opsPrint('Contact review opened','success');
 }
 if(['email','phone'].includes(action)&&args[2]){
  try{
   const type=action==='email'?'Email':'Phone';const n=contactFindOrAdd(type,args[2]);select('node',n.id);
   await contactInspect(n,args[3]||'');return opsPrint('Contact review opened; approve findings before importing','success');
  }catch(err){return opsPrint(String(err.message||err),'error')}
 }
 opsPrint('Usage: contact email <address> | contact phone <+number> [region] | contact inspect','error');
};
