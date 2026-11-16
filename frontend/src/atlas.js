
(()=>{'use strict';
const TYPES={Phone:'#79bcca',Domain:'#b78aea',Website:'#83b6f4','IP Address':'#a69bef',Organization:'#4bcbd9',Person:'#de9ad1',Email:'#6bc7ad',Username:'#c0a9ec',Place:'#86c1a5',Document:'#b1bfd9',Event:'#e1a58e',Dataset:'#77abc9'};
const SYMBOL={Phone:'☎',Domain:'D',Website:'W','IP Address':'IP',Organization:'O',Person:'P',Email:'@',Username:'U',Place:'L',Document:'F',Event:'E',Dataset:'S'};
const STORAGE='atlas-research-v0.10',LEGACY_STORAGE='atlas-research-v0.2',OLDER_STORAGE='atlas-research-v0.1';
let atlasAccessMode=null;
const $=id=>document.getElementById(id);
const demo=()=>({title:'OSINT Network · Demo',isDemo:true,nodes:[
{id:'n1',label:'Northwind Research (fictional)',type:'Organization',x:-278,y:-15,description:'Fictional organization to illustrate an investigation. Not a real-world attribution.',citation:'DEMO / fabricated example',url:''},
{id:'n2',label:'northwind.example',type:'Domain',x:-40,y:-140,description:'Reserved .example domain. This name does not represent live internet infrastructure.',citation:'DEMO / fabricated example',url:''},
{id:'n3',label:'https://www.northwind.example',type:'Website',x:238,y:-132,description:'Illustrative URL only.',citation:'DEMO / fabricated example',url:''},
{id:'n4',label:'192.0.2.10',type:'IP Address',x:268,y:55,description:'Documentation-only IP address (TEST-NET-1). Not a live target.',citation:'DEMO / fabricated example',url:''},
{id:'n5',label:'research@northwind.example',type:'Email',x:-68,y:86,description:'Fictional email address.',citation:'DEMO / fabricated example',url:''},
{id:'n6',label:'@northwind_demo',type:'Username',x:-266,y:187,description:'Fictional username. Do not infer identity from matching names.',citation:'DEMO / fabricated example',url:''},
{id:'n7',label:'Investigation note #1',type:'Document',x:165,y:216,description:'Illustrative research note. All connections in this project are unverified demonstration claims.',citation:'DEMO / fabricated example',url:''}
],edges:[
{id:'e1',source:'n1',target:'n2',label:'hypothetical domain',confidence:'Unverified',citation:'FICTIONAL DEMO ONLY',url:'',notes:''},
{id:'e2',source:'n2',target:'n3',label:'hypothetical website',confidence:'Unverified',citation:'FICTIONAL DEMO ONLY',url:'',notes:''},
{id:'e3',source:'n2',target:'n4',label:'hypothetical A record',confidence:'Unverified',citation:'FICTIONAL DEMO ONLY',url:'',notes:'Not a DNS lookup. The IP is reserved for documentation.'},
{id:'e4',source:'n1',target:'n5',label:'hypothetical contact',confidence:'Unverified',citation:'FICTIONAL DEMO ONLY',url:'',notes:''},
{id:'e5',source:'n1',target:'n6',label:'hypothetical account',confidence:'Unverified',citation:'FICTIONAL DEMO ONLY',url:'',notes:''},
{id:'e6',source:'n7',target:'n1',label:'mentions',confidence:'Unverified',citation:'FICTIONAL DEMO ONLY',url:'',notes:''}
]});
function validHttpUrl(s){try{let u=new URL(s);return u.protocol==='https:'||u.protocol==='http:'}catch{return false}}
function decodeProject(v){if(!v||!Array.isArray(v.nodes)||!Array.isArray(v.edges))throw Error('This is not an Atlas graph JSON file.');if(v.nodes.length>2000||v.edges.length>8000)throw Error('Maximum 2,000 entities and 8,000 connections per project.');let seen=new Set();let nodes=v.nodes.map((n,i)=>{let id=String(n.id??'n'+i);if(seen.has(id))throw Error('Duplicate entity ID.');seen.add(id);return {id,label:String(n.label||'Untitled').slice(0,130),type:TYPES[n.type]?n.type:'Document',x:Number.isFinite(n.x)?Math.max(-50000,Math.min(50000,n.x)):Math.cos(i)*240,y:Number.isFinite(n.y)?Math.max(-50000,Math.min(50000,n.y)):Math.sin(i)*240,description:String(n.description||'').slice(0,4000),citation:String(n.citation||'').slice(0,600),url:String(n.url||'').slice(0,1000),externalId:String(n.externalId||'').slice(0,80)}});let edges=v.edges.filter(e=>seen.has(String(e.source))&&seen.has(String(e.target))).map((e,i)=>({id:String(e.id??'e'+i),source:String(e.source),target:String(e.target),label:String(e.label||'connected to').slice(0,130),confidence:['Documented','Probable','Unverified'].includes(e.confidence)?e.confidence:'Unverified',citation:String(e.citation||'').slice(0,600),url:String(e.url||'').slice(0,1000),notes:String(e.notes||'').slice(0,4000),provider:String(e.provider||'').slice(0,60),observedAt:String(e.observedAt||'').slice(0,40)}));return {title:String(v.title||'Untitled research').slice(0,150),isDemo:!!v.isDemo,nodes,edges,history:Array.isArray(v.history)?v.history.slice(-80).map(h=>({provider:String(h.provider||'').slice(0,40),subject:String(h.subject||'').slice(0,130),count:Number(h.count)||0,at:String(h.at||'').slice(0,40)})):[]}}
let project=demo(); // Never render a prior operator's locally cached evidence before authentication.
let selected=null,mode=null,editingId=null,spawn=null,transformState=null,view={x:0,y:0,scale:1},stage={w:0,h:0},pointer=null,dirty=true,toastTimeout=null;
const canvas=$('graph'),ctx=canvas.getContext('2d');
function save(){if(atlasAccessMode!=='users')try{localStorage.setItem(STORAGE,JSON.stringify(project))}catch{}; scheduleServerSave()}
function toast(msg){let el=$('status');el.textContent=msg;el.classList.add('show');clearTimeout(toastTimeout);toastTimeout=setTimeout(()=>el.classList.remove('show'),2800)}
function refresh(){save();renderUI();draw();}
function make(tag,className,text){let el=document.createElement(tag);if(className)el.className=className;if(text!=null)el.textContent=text;return el}
function rowDetail(container,label,value){let l=make('div','fieldlabel',label),v=make('div','detailvalue',value||'—');if(!value)v.classList.add('muted');container.append(l,v)}
function sourceLink(container,url){if(!validHttpUrl(url))return;let a=make('a','linkline','Open source ↗');a.href=url;a.target='_blank';a.rel='noopener noreferrer';container.append(a)}
function renderUI(){
$('projectTitle').textContent=project.title;$('demoChip').textContent=project.isDemo?'FICTIONAL EXAMPLE':'DATABASE PROJECT';$('nodeCount').textContent=project.nodes.length;$('edgeCount').textContent=project.edges.length;renderRunLog();
const q=$('search').value.toLowerCase().trim();const list=$('entityList');list.replaceChildren();let matched=project.nodes.filter(n=>(atlasTypeFilterValue==='All'||n.type===atlasTypeFilterValue)&&[n.label,n.type,n.description,n.citation].some(v=>String(v||'').toLowerCase().includes(q)));
for(let n of matched){let btn=make('button','entitybutton'+(selected?.kind==='node'&&selected.id===n.id?' active':''));btn.type='button';btn.title=n.label;let dot=make('span','dot');dot.style.background=TYPES[n.type];btn.append(dot,make('span','',n.label));btn.onclick=()=>{select('node',n.id);atlasFocusNode(n)};list.append(btn)}if(!matched.length){list.append(make('div','subtle',q?'No matching entities':'Your project is empty'))}
const count=$('typeCounts');count.replaceChildren();for(let [type,color] of Object.entries(TYPES)){let r=make('div','typecount');let l=make('span');let dot=make('span','dot');dot.style.background=color;l.append(dot,document.createTextNode(type));r.append(l,make('span','',project.nodes.filter(n=>n.type===type).length));count.append(r)}
renderDetails();}
function renderDetails(){let root=$('details');root.replaceChildren();if(!selected){let e=make('div','empty');e.innerHTML='<svg width="65" height="65" viewBox="0 0 65 65" fill="none"><circle cx="16" cy="17" r="6" stroke="#7dd6c4" stroke-width="2"/><circle cx="48" cy="22" r="6" stroke="#8b9fe8" stroke-width="2"/><circle cx="30" cy="49" r="6" stroke="#f19b91" stroke-width="2"/><path d="M22 18l20 3M18 23l10 20M44 27L33 44" stroke="#66889a" stroke-width="2"/></svg>';e.append(make('strong','','Explore your research'),make('div','','Select a node or connection to inspect its metadata and evidence.'));root.append(e);return}
if(selected.kind==='node'){
let n=project.nodes.find(n=>n.id===selected.id);if(!n){selected=null;renderDetails();return};let hd=make('div','detailtop'),ico=make('div','largeicon',SYMBOL[n.type]);ico.style.background=TYPES[n.type]+'26';ico.style.color=TYPES[n.type];let header=make('div');header.append(make('div','detailname',n.label),make('div','subtle',n.type));hd.append(ico,header);root.append(hd);rowDetail(root,'Description',n.description);rowDetail(root,'Source citation',n.citation);if(n.externalId)rowDetail(root,'External identifier',n.externalId);sourceLink(root,n.url);
let buttons=make('div','actionrow'),edit=make('button','button','Edit entity'),del=make('button','button danger','Delete');edit.onclick=()=>openModal('entity',n.id);del.onclick=()=>{if(confirm('Delete '+n.label+' and all its connections?')){project.edges=project.edges.filter(e=>e.source!==n.id&&e.target!==n.id);project.nodes=project.nodes.filter(v=>v.id!==n.id);selected=null;refresh();toast('Entity deleted.')}};buttons.append(edit,del);root.append(buttons);
// Passive, explicit OSINT actions. Nothing is queried until the analyst clicks a button.
let actions=make('div','actionrow');
if(n.type==='Website'||n.type==='Email'){
  let extract=make('button','button primary','Extract domain');extract.onclick=()=>extractDomain(n);actions.append(extract);
}
if(n.type==='Domain'){
  let dns=make('button','button primary','Resolve DNS');dns.onclick=()=>resolveDns(n,dns);actions.append(dns);
  let rdap=make('button','button quiet','RDAP registration');rdap.onclick=()=>runRegistration(n,'rdap');actions.append(rdap);
  let ct=make('button','button quiet','CT subdomains');ct.onclick=()=>runRegistration(n,'ct');actions.append(ct);
}
if(['Organization','Person','Place','Event'].includes(n.type)){
  let wikidata=make('button','button primary','Wikidata research');wikidata.onclick=()=>runWikidata(n);actions.append(wikidata);
}
if(n.type==='IP Address'){
  let dns=make('button','button quiet','DNS reverse lookup');dns.onclick=()=>reverseDns(n,dns);actions.append(dns);
}
if(actions.children.length){root.append(make('div','sectionhead','Passive transforms'),actions);root.append(make('div','fineprint','Passive public-data lookups run only when clicked. Findings are not proof of shared ownership, identity or control; review evidence before importing.'))}
let related=project.edges.filter(e=>e.source===n.id||e.target===n.id);root.append(make('div','sectionhead',`Connections (${related.length})`));for(let edge of related){let other=project.nodes.find(m=>m.id===(edge.source===n.id?edge.target:edge.source));if(!other)continue;let b=make('button','relation',`${edge.label} · ${other.label}`);b.append(make('small','',edge.confidence+(edge.citation?' · '+edge.citation:'')));b.onclick=()=>select('edge',edge.id);root.append(b)}
}else{
let e=project.edges.find(e=>e.id===selected.id);if(!e){selected=null;renderDetails();return}let a=project.nodes.find(n=>n.id===e.source),b=project.nodes.find(n=>n.id===e.target);let hd=make('div','detailtop'),ico=make('div','largeicon','↗');hd.append(ico,make('div','detailname',e.label));root.append(hd);rowDetail(root,'From',a?.label);rowDetail(root,'To',b?.label);rowDetail(root,'Evidence strength',e.confidence);rowDetail(root,'Evidence citation',e.citation);if(e.provider)rowDetail(root,'Research provider',e.provider);if(e.observedAt)rowDetail(root,'Observed UTC',e.observedAt);sourceLink(root,e.url);rowDetail(root,'Notes / temporal context',e.notes);
if(!e.citation&&!e.url)root.append(make('div','banner','No evidence is recorded for this claim yet.'));let buttons=make('div','actionrow'),edit=make('button','button','Edit connection'),del=make('button','button danger','Delete');edit.onclick=()=>openModal('edge',e.id);del.onclick=()=>{if(confirm('Delete this connection?')){project.edges=project.edges.filter(v=>v.id!==e.id);selected=null;refresh();toast('Connection deleted.')}};buttons.append(edit,del);root.append(buttons)} }
function select(kind,id){selected=kind?{kind,id}:null;renderUI();draw()}
// Allow the entire spatial extent of a large imported graph to fit in the view.
// The former .25 floor could crop most of a wide network, even when pressing Fit.
const ATLAS_MIN_ZOOM=0.003;
function fit(){
 const canvasBounds=canvas.getBoundingClientRect();
 const top=atlasStage.getBoundingClientRect().bottom-canvasBounds.top+12;
 const sheetBottom=!atlasInspector.hidden&&matchMedia('(max-width:850px)').matches
  ?atlasInspector.getBoundingClientRect().top-canvasBounds.top:Infinity;
 const bottom=Math.min(atlasHud.getBoundingClientRect().top-canvasBounds.top,sheetBottom)-12;
 const drawableHeight=Math.max(1,bottom-top);
 const centerY=top+drawableHeight/2;
 if(!project.nodes.length){view={x:stage.w/2,y:centerY,scale:1};draw();return}
 const xs=project.nodes.map(n=>n.x),ys=project.nodes.map(n=>n.y);
 const a=Math.min(...xs),b=Math.max(...xs),c=Math.min(...ys),d=Math.max(...ys);
 const scale=Math.max(ATLAS_MIN_ZOOM,Math.min(1.45,
  Math.max(1,stage.w-32)/(b-a+150),drawableHeight/(d-c+110)));
 view={scale,x:stage.w/2-(a+b)/2*scale,y:centerY-(c+d)/2*scale};
 draw();
}
function resize(){let rect=canvas.getBoundingClientRect(),ratio=Math.min(2,devicePixelRatio||1);stage={w:rect.width,h:rect.height};canvas.width=Math.round(rect.width*ratio);canvas.height=Math.round(rect.height*ratio);ctx.setTransform(ratio,0,0,ratio,0,0);draw()}
function roundRect(x,y,w,h,r){ctx.beginPath();ctx.roundRect(x,y,w,h,r)}
function draw(){if(!ctx)return;ctx.clearRect(0,0,stage.w,stage.h);
ctx.save();ctx.translate(view.x,view.y);ctx.scale(view.scale,view.scale);
// grid of quiet dots, in world space
const left=-view.x/view.scale,top=-view.y/view.scale,right=(stage.w-view.x)/view.scale,bottom=(stage.h-view.y)/view.scale,step=42;ctx.fillStyle='#3b4c6038';for(let x=Math.floor(left/step)*step;x<right;x+=step)for(let y=Math.floor(top/step)*step;y<bottom;y+=step){ctx.beginPath();ctx.arc(x,y,1.1,0,2*Math.PI);ctx.fill()}
for(let e of project.edges){let a=project.nodes.find(n=>n.id===e.source),b=project.nodes.find(n=>n.id===e.target);if(!a||!b)continue;let selectedEdge=selected?.kind==='edge'&&selected.id===e.id,deltaX=b.x-a.x,deltaY=b.y-a.y,dist=Math.hypot(deltaX,deltaY)||1,ux=deltaX/dist,uy=deltaY/dist;let x1=a.x+ux*34,y1=a.y+uy*24,x2=b.x-ux*34,y2=b.y-uy*24;
ctx.strokeStyle=selectedEdge?'#affff2':e.confidence==='Unverified'?'#9da4c8a6':e.confidence==='Probable'?'#bd8ee4b8':'#4dc5d6bb';ctx.lineWidth=selectedEdge?2.6:1.7;ctx.setLineDash(e.confidence==='Unverified'?[6,5]:[]);ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();ctx.setLineDash([]);let angle=Math.atan2(y2-y1,x2-x1);ctx.fillStyle=ctx.strokeStyle;ctx.beginPath();ctx.moveTo(x2,y2);ctx.lineTo(x2-8*Math.cos(angle-.45),y2-8*Math.sin(angle-.45));ctx.lineTo(x2-8*Math.cos(angle+.45),y2-8*Math.sin(angle+.45));ctx.closePath();ctx.fill();let mx=(a.x+b.x)/2,my=(a.y+b.y)/2;ctx.font='11px system-ui';let text=e.label.length>24?e.label.slice(0,22)+'…':e.label;let width=ctx.measureText(text).width+16;roundRect(mx-width/2,my-11,width,22,7);ctx.fillStyle=selectedEdge?'#144348':'#0e1928';ctx.fill();ctx.strokeStyle=selectedEdge?'#6af1e0':'#354860';ctx.lineWidth=1;ctx.stroke();ctx.fillStyle=selectedEdge?'#e5fffc':'#bbcede';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(text,mx,my)}
for(let n of project.nodes){let sel=selected?.kind==='node'&&selected.id===n.id,color=TYPES[n.type]||'#7fc6d7';
ctx.shadowColor=sel?color+'92':'#00000066';ctx.shadowBlur=sel?20:7;ctx.beginPath();ctx.arc(n.x,n.y-12,19,0,Math.PI*2);ctx.fillStyle='#102237';ctx.fill();ctx.shadowBlur=0;ctx.lineWidth=sel?2.5:1.6;ctx.strokeStyle=sel?'#c0f3f7':color;ctx.stroke();
ctx.fillStyle=color;ctx.font='700 16px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(SYMBOL[n.type],n.x,n.y-12);
ctx.font='600 11px system-ui';let name=n.label;while(ctx.measureText(name).width>128&&name.length>1)name=name.slice(0,-1);if(name!==n.label)name+='…';const nameWidth=Math.min(148,ctx.measureText(name).width+24);
roundRect(n.x-nameWidth/2,n.y+12,nameWidth,23,5);ctx.fillStyle=sel?'#17364a':'#101d2d';ctx.fill();ctx.lineWidth=1;ctx.strokeStyle=sel?color:'#304d65';ctx.stroke();ctx.fillStyle='#e5f0fc';ctx.fillText(name,n.x,n.y+24);
ctx.fillStyle='#93b0c8';ctx.font='9px system-ui';ctx.fillText(n.type.toUpperCase(),n.x,n.y+46)}
ctx.restore();}
function point(ev){let r=canvas.getBoundingClientRect();return{x:ev.clientX-r.left,y:ev.clientY-r.top}}function world(p){return{x:(p.x-view.x)/view.scale,y:(p.y-view.y)/view.scale}}
function nodeAt(p){let w=world(p);return [...project.nodes].reverse().find(n=>Math.abs(w.x-n.x)<=74&&Math.abs(w.y-n.y)<=29)}
function segDist(p,a,b){let dx=b.x-a.x,dy=b.y-a.y,t=Math.max(0,Math.min(1,((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy||1)));return Math.hypot(p.x-(a.x+t*dx),p.y-(a.y+t*dy))}
function edgeAt(p){let w=world(p),best=null,min=Infinity;for(let e of project.edges){let a=project.nodes.find(n=>n.id===e.source),b=project.nodes.find(n=>n.id===e.target);if(!a||!b)continue;let d=segDist(w,a,b);if(d<min){min=d;best=e}}return min<12/view.scale?best:null}
canvas.addEventListener('pointerdown',ev=>{if(ev.button!==0)return;canvas.setPointerCapture(ev.pointerId);let p=point(ev),n=nodeAt(p),e=n?null:edgeAt(p);if(n)select('node',n.id);else if(e)select('edge',e.id);else if(!atlasPerfSettings.focus)select(null,null);pointer={kind:n?'node':'pan',id:n?.id,start:p,last:p,moved:false}});
canvas.addEventListener('pointermove',ev=>{let p=point(ev);if(!pointer){canvas.style.cursor=nodeAt(p)?'pointer':edgeAt(p)?'pointer':'grab';return}let dx=p.x-pointer.last.x,dy=p.y-pointer.last.y;if(Math.hypot(p.x-pointer.start.x,p.y-pointer.start.y)>3)pointer.moved=true;if(pointer.kind==='node'){let n=project.nodes.find(n=>n.id===pointer.id);if(n){n.x+=dx/view.scale;n.y+=dy/view.scale}}else{view.x+=dx;view.y+=dy}pointer.last=p;canvas.classList.add('dragging');draw()});
function endDrag(){if(pointer?.kind==='node'&&pointer.moved){save()}pointer=null;canvas.classList.remove('dragging')}
canvas.addEventListener('pointerup',endDrag);canvas.addEventListener('pointercancel',endDrag);
canvas.addEventListener('wheel',ev=>{ev.preventDefault();let p=point(ev),scale=Math.max(ATLAS_MIN_ZOOM,Math.min(3,view.scale*(ev.deltaY<0?1.11:.90))),k=scale/view.scale;view.x=p.x-(p.x-view.x)*k;view.y=p.y-(p.y-view.y)*k;view.scale=scale;draw()},{passive:false});
canvas.addEventListener('dblclick',ev=>{let p=point(ev);if(!nodeAt(p)&&!edgeAt(p)){spawn=world(p);openModal('entity')}});
function zoom(f){let x=stage.w/2,y=stage.h/2,s=Math.max(ATLAS_MIN_ZOOM,Math.min(3,view.scale*f)),k=s/view.scale;view.x=x-(x-view.x)*k;view.y=y-(y-view.y)*k;view.scale=s;draw()}
function generateId(prefix){let id;do{id=prefix+Math.random().toString(36).slice(2,11)}while(project.nodes.some(n=>n.id===id)||project.edges.some(e=>e.id===id));return id}
function cleanDomain(s){
  s=String(s||'').trim().toLowerCase().replace(/\.$/,'');
  if(!s||s.length>253||s.includes('/')||s.includes('@')||s.includes(' '))return null;
  try{s=new URL('https://'+s).hostname}catch{return null}
  if(!/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$/i.test(s))return null;
  return s;
}
function classifyLead(value){
  let raw=value.trim();if(!raw)return null;
  if(/^https?:\/\//i.test(raw)){try{let u=new URL(raw);if(!cleanDomain(u.hostname))return null;return{type:'Website',label:u.href}}catch{return null}}
  if(/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(raw)){if(!cleanDomain(raw.split('@')[1]))return null;return{type:'Email',label:raw}}
  if(/^@(?=.{2,80}$)[a-zA-Z0-9_.-]+$/.test(raw))return{type:'Username',label:raw};
  if(/^(?:\d{1,3}\.){3}\d{1,3}$/.test(raw)&&raw.split('.').every(x=>+x>=0&&+x<=255))return{type:'IP Address',label:raw};
  if(cleanDomain(raw))return{type:'Domain',label:cleanDomain(raw)};
  return{type:'Organization',label:raw.slice(0,130)};
}
function findOrAdd(type,label,parent){
  let node=project.nodes.find(n=>n.type===type&&n.label.toLowerCase()===label.toLowerCase());
  if(node)return node;
  let base=parent||project.nodes[project.nodes.length-1]||{x:0,y:0};
  node={id:generateId('n'),type,label,x:base.x+205,y:base.y+((project.nodes.length%5)-2)*92,description:'',citation:'',url:'',externalId:''};
  project.nodes.push(node);return node;
}
function addEvidenceEdge(source,target,label,sourceUrl,notes,citation){
  if(source.id===target.id)return false;
  if(project.edges.some(e=>e.source===source.id&&e.target===target.id&&e.label===label&&e.url===(sourceUrl||'')))return false;
  project.edges.push({id:generateId('e'),source:source.id,target:target.id,label,confidence:'Documented',citation:citation||'Derived directly from researcher-provided input',url:sourceUrl||'',notes:notes||''});return true;
}
function extractDomain(n){
  let domain=null;
  if(n.type==='Website'){try{domain=cleanDomain(new URL(n.label).hostname)}catch{}}
  else if(n.type==='Email')domain=cleanDomain((n.label.split('@')[1]||''));
  if(!domain){toast('Unable to extract a valid domain.');return}
  let node=findOrAdd('Domain',domain,n);
  addEvidenceEdge(n,node,n.type==='Email'?'email domain':'website hostname',n.url,'Deterministically extracted from the entity value; this does not imply ownership.','Derived from input string');
  select('node',node.id);refresh();fit();toast('Domain extracted and connected');
}
function createDNSNodeAndEdge(n,type,label,url,observation){
  let linked=findOrAdd(type,label,n);
  return addEvidenceEdge(n,linked,observation.record+' record',url,'Observed '+observation.time+' (UTC). DNS records can change; this does not prove a shared owner.','Google Public DNS JSON response');
}
async function fetchDNS(name,type){
  let url='https://dns.google/resolve?name='+encodeURIComponent(name)+'&type='+encodeURIComponent(type);
  let res=await fetch(url,{headers:{Accept:'application/dns-json'},signal:AbortSignal.timeout(12000)});
  if(!res.ok)throw Error('HTTP '+res.status);
  let data=await res.json();
  if(data.Status!==0&&data.Status!==3)throw Error('DNS status '+data.Status);
  return {url,records:Array.isArray(data.Answer)?data.Answer:[]};
}
async function resolveDns(n,button){
  let domain=cleanDomain(n.label);if(!domain){toast('This entity is not a valid domain.');return}
  button.disabled=true;button.textContent='Resolving…';
  let saved=0,failed=0;
  try{
    let all=await Promise.allSettled(['A','AAAA','MX','NS','CNAME'].map(type=>fetchDNS(domain,type).then(data=>({type,...data}))));
    for(let item of all){if(item.status==='rejected'){failed++;continue}
      let result=item.value,now=new Date().toISOString();
      for(let ans of result.records.slice(0,30)){
        let type={1:'A',28:'AAAA',15:'MX',2:'NS',5:'CNAME'}[ans.type];if(!type||type!==result.type)continue;
        let val=String(ans.data||'').trim(),destType=(type==='A'||type==='AAAA')?'IP Address':'Domain';
        if(type==='MX')val=val.replace(/^\d+\s+/,'');
        if(destType==='Domain')val=cleanDomain(val);
        else if(type==='A'&&!/^(?:\d{1,3}\.){3}\d{1,3}$/.test(val))continue;
        else if(type==='AAAA'&&!/^[a-f0-9:]+$/i.test(val))continue;
        if(!val)continue;
        if(createDNSNodeAndEdge(n,destType,val,result.url,{record:type,time:now}))saved++;
      }
    }
    refresh();if(saved)fit();
    toast(saved?'Added '+saved+' sourced DNS connection(s)'+(failed?' · some queries failed':''):(failed===5?'DNS unavailable — check connection or browser permissions':'No new DNS records found'));
  }catch(err){toast('DNS lookup failed: '+err.message)}
  finally{button.disabled=false;button.textContent='Resolve DNS'}
}
async function reverseDns(n,button){
  let ip=n.label.trim().split('.');if(ip.length!==4||!ip.every(x=>/^\d{1,3}$/.test(x)&&Number(x)<256)){toast('Reverse lookup currently supports IPv4 addresses only');return}
  let ptr=ip.reverse().join('.')+'.in-addr.arpa';button.disabled=true;button.textContent='Looking up…';
  try{let r=await fetchDNS(ptr,'PTR'),saved=0;
    for(let ans of r.records.slice(0,20)){if(ans.type!==12)continue;let name=cleanDomain(String(ans.data||'').replace(/\.$/,''));if(!name)continue;let node=findOrAdd('Domain',name,n);if(addEvidenceEdge(n,node,'PTR record',r.url,'Observed '+new Date().toISOString()+' UTC. PTR does not establish ownership.','Google Public DNS JSON response'))saved++}
    refresh();if(saved)fit();toast(saved?'Added '+saved+' reverse-DNS connection(s)':'No new PTR records found');
  }catch(err){toast('Reverse DNS unavailable: '+err.message)}finally{button.disabled=false;button.textContent='DNS reverse lookup'}
}

// Phase 2: evidence-first, reviewable public API transforms.
const TRANSFORM_LIMIT=30, FETCH_TIMEOUT=15000;
function renderRunLog(){
  const root=$('runLog');root.replaceChildren();const entries=(project.history||[]).slice(-5).reverse();
  if(!entries.length){root.textContent='No transforms imported yet';return}
  for(const h of entries){const item=make('div','runitem');item.append(make('strong','',`${h.provider}: ${h.count} finding(s)`),make('small','',`${h.subject} · ${h.at.slice(0,16).replace('T',' ')} UTC`));root.append(item)}
}
function closeTransform(){transformState=null;$('transformBack').classList.remove('open');$('transformBody').replaceChildren();$('transformFallback').hidden=true;$('rawTransform').value=''}
function showTransform(title,summary){if(transformState)transformState.projectId=activeProjectId;$('transformTitle').textContent=title;$('transformSummary').textContent=summary;$('transformBack').classList.add('open');$('transformBody').replaceChildren();$('transformFallback').hidden=true;$('commitTransform').disabled=true}
function failTransform(err){const msg=make('div','transformnote','Direct API request failed: '+String(err?.message||err).slice(0,160)+'. Some public providers block cross-origin browser requests. You can paste the official JSON response below.');$('transformBody').replaceChildren(msg);$('transformFallback').hidden=false;$('commitTransform').disabled=true}
async function fetchPublicJSON(url){const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),FETCH_TIMEOUT);try{const res=await fetch(url,{method:'GET',credentials:'omit',signal:controller.signal,headers:{Accept:'application/json'}});if(!res.ok)throw Error('HTTP '+res.status);const text=await res.text();if(text.length>2000000)throw Error('Response exceeds 2 MB safety limit');return JSON.parse(text)}finally{clearTimeout(timer)}}
function transformRecord(type,label,relation,sourceUrl,citation,notes,externalId=''){
  return {type,label:String(label||'').slice(0,130),relation,sourceUrl,citation,notes,externalId};
}
function showTransformRows(rows,info){
 const root=$('transformBody');root.replaceChildren();transformState.rows=rows.slice(0,TRANSFORM_LIMIT);
 const meta=make('div','transformmeta');meta.append(make('span','chip',transformState.provider),make('span','chip',`${transformState.rows.length} candidate finding(s)`));root.append(meta);
 if(info)root.append(make('p','fineprint',info));
 if(!transformState.rows.length){root.append(make('div','transformnote','No supported relationships were found. Nothing was imported.'));$('commitTransform').disabled=true;return}
 for(const [i,r] of transformState.rows.entries()){
  const label=make('label','transformitem'),check=document.createElement('input');
  check.type='checkbox';check.checked=!transformState.requireSelection;check.dataset.row=String(i);
  check.addEventListener('change',()=>{$('commitTransform').disabled=!root.querySelector('input[type=checkbox]:checked')});
  const wrap=make('span');
  wrap.append(make('strong','',`${r.relation} → ${r.label}`),
    make('small','',`${r.type} · ${r.confidence||'Unverified'} · ${r.citation||'No citation supplied'}`));
  if(r.notes)wrap.append(make('small','atlas-transform-evidence',String(r.notes).slice(0,480)));
  if(validHttpUrl(r.sourceUrl)){
   const link=make('a','atlas-transform-evidence-link','Inspect supporting source ↗');
   link.href=r.sourceUrl;link.target='_blank';link.rel='noopener noreferrer';
   link.addEventListener('click',event=>event.stopPropagation());wrap.append(link);
  }
  label.append(check,wrap);root.append(label);
 }
 $('commitTransform').disabled=!!transformState.requireSelection;
}
function importReviewed(){const s=transformState;if(!s||!Array.isArray(s.rows))return;if(s.projectId!==undefined&&s.projectId!==activeProjectId){toast('Investigation changed during review. Rerun the lookup.');closeTransform();return;}const chosen=[...$('transformBody').querySelectorAll('input[type=checkbox]:checked')].map(el=>s.rows[Number(el.dataset.row)]).filter(Boolean);if(!chosen.length)return;
 if(project.nodes.length+chosen.length>2000||project.edges.length+chosen.length>8000){toast('Project size limit exceeded');return}
 const parent=project.nodes.find(n=>n.id===s.nodeId);if(!parent){toast('Source entity no longer exists');closeTransform();return}
 if(s.provider==='Wikidata'&&s.qid){if(parent.externalId&&parent.externalId!==s.qid){toast('This entity already has a different Wikidata ID');return}parent.externalId=s.qid;parent.url=parent.url||`https://www.wikidata.org/wiki/${s.qid}`;parent.citation=parent.citation||`Researcher-confirmed Wikidata entity ${s.qid}`}
 let added=0;const when=new Date().toISOString();for(const r of chosen){
  // Wikidata records use stable QIDs, never auto-merge unrelated names.
  let node=r.externalId?project.nodes.find(n=>n.externalId===r.externalId):project.nodes.find(n=>n.type===r.type&&n.label.toLowerCase()===r.label.toLowerCase());
  if(!node){const base=parent;node={id:generateId('n'),type:r.type,label:r.label,x:base.x+205+Math.floor(added/5)*95,y:base.y+((project.nodes.length%7)-3)*84,description:'',citation:r.citation,url:r.sourceUrl||'',externalId:r.externalId||''};project.nodes.push(node)}
  if(node.id===parent.id)continue;
  if(project.edges.some(e=>e.source===parent.id&&e.target===node.id&&e.label===r.relation&&e.url===r.sourceUrl))continue;
  project.edges.push({id:generateId('e'),source:parent.id,target:node.id,label:r.relation,confidence:['Documented','Probable','Unverified'].includes(r.confidence)?r.confidence:'Documented',citation:r.citation,url:r.sourceUrl,notes:`Observed ${when}. ${r.notes}`,provider:s.provider,observedAt:when});added++
 }
 if(!project.history)project.history=[];project.history.push({provider:s.provider,subject:parent.label,count:added,at:when});project.history=project.history.slice(-80);closeTransform();refresh();if(added)fit();toast(`Imported ${added} evidence-backed connection(s)`);s.afterImport?.(chosen)
}
async function runWikidata(node){
 transformState={provider:'Wikidata',nodeId:node.id,rows:[],phase:'search'};showTransform('Wikidata research','Search results must be disambiguated before any relationship is imported.');
 const url='https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&language=en&limit=6&origin=*&search='+encodeURIComponent(node.label);
 const root=$('transformBody');root.append(make('p','subtle','Searching Wikidata…'));
 try{const data=await fetchPublicJSON(url);if(transformState?.nodeId!==node.id)return;showWikidataCandidates((Array.isArray(data.search)?data.search:[]).slice(0,6),node)}catch(err){failTransform(err);$('transformFallback').hidden=true}
}
function showWikidataCandidates(candidates,node){const root=$('transformBody');root.replaceChildren();$('commitTransform').disabled=true;
 if(!candidates.length){root.append(make('div','transformnote','No Wikidata matches found. Try a more specific name.'));return}
 root.append(make('p','fineprint','Choose the exact real-world identity. Similar names are not evidence of identity.'));
 for(const item of candidates){if(!/^Q\d+$/.test(item.id||''))continue;const b=make('button','relation',`${item.label||item.id} (${item.id})`);b.append(make('small','',item.description||'No description available'));b.onclick=()=>loadWikidataEntity(node,item.id,item.label);root.append(b)}
}
const WIKI_PROPS={P17:['country','Place'],P159:['headquarters location','Place'],P131:['located in administrative entity','Place'],P112:['founded by','Person'],P169:['chief executive (Wikidata statement)','Person'],P127:['owned by (Wikidata statement)','Organization'],P749:['parent organization','Organization'],P355:['subsidiary','Organization'],P463:['member of','Organization'],P361:['part of','Organization'],P856:['official website','Website']};
async function getWikidata(ids,props){const url='https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&origin=*&languages=en&props='+encodeURIComponent(props)+'&ids='+encodeURIComponent(ids.join('|'));return fetchPublicJSON(url)}
async function loadWikidataEntity(node,qid,label){if(!/^Q\d+$/.test(qid))return;transformState={provider:'Wikidata',nodeId:node.id,qid,rows:[]};$('transformBody').replaceChildren(make('p','subtle','Loading statements for '+label+' ('+qid+')…'));
 try{
  const data=await getWikidata([qid],'claims|labels|descriptions');if(transformState?.qid!==qid)return;const entity=data?.entities?.[qid];if(!entity)throw Error('Wikidata item not found');
  const claims=[];for(const [prop,[relation,type]] of Object.entries(WIKI_PROPS)){
   for(const entry of (entity.claims?.[prop]||[]).slice(0,7)){if(entry.rank==='deprecated'||entry.mainsnak?.snaktype!=='value')continue;let val=entry.mainsnak.datavalue?.value;
    if(prop==='P856'){const href=String(val||'');if(validHttpUrl(href))claims.push({qid:null,type,label:href,relation,prop,statementId:entry.id})}
    else{const target=val?.id;if(/^Q\d+$/.test(target||''))claims.push({qid:target,type,label:target,relation,prop,statementId:entry.id})}
   }
  }
  const targets=[...new Set(claims.map(x=>x.qid).filter(Boolean))].slice(0,40);let dict={};if(targets.length){const detail=await getWikidata(targets,'labels');dict=detail.entities||{}}
  if(transformState?.qid!==qid)return;
  const rows=claims.map(c=>{const caption=c.qid?(dict[c.qid]?.labels?.en?.value||c.qid):c.label;return transformRecord(c.type,caption,c.relation,`https://www.wikidata.org/wiki/${qid}`,`Wikidata ${qid} / ${c.prop}${c.statementId?' / '+c.statementId:''}`,`Wikidata statement; may be incomplete, disputed or historical. Review qualifiers and references at source.`,c.qid||'')}).filter(r=>r.label);
  showTransformRows(rows,'Source: Wikidata '+qid+'. A Wikidata statement is not independent verification; inspect its qualifiers, references and dates before relying on it.');
 }catch(err){failTransform(err);$('transformFallback').hidden=true}
}
function rdapCandidates(data,domain,url){
 if(!data||typeof data!=='object'||Array.isArray(data))throw Error('RDAP response must be an object');
 const rows=[];for(const ns of (Array.isArray(data.nameservers)?data.nameservers:[]).slice(0,25)){
   const name=cleanDomain(ns.ldhName||ns.unicodeName||'');if(name)rows.push(transformRecord('Domain',name,'RDAP nameserver',url,'RDAP registration object',`Nameserver listed in registration response for ${domain}; does not establish ownership.`));
 }
 for(const ent of (Array.isArray(data.entities)?data.entities:[])){
  if(!Array.isArray(ent.roles)||!ent.roles.includes('registrar'))continue;
  const card=Array.isArray(ent.vcardArray?.[1])?ent.vcardArray[1]:[];
  const fn=card.find(field=>Array.isArray(field)&&field[0]==='fn');const org=card.find(field=>Array.isArray(field)&&field[0]==='org');
  const name=String(fn?.[3]||org?.[3]||ent.handle||'').slice(0,130);
  if(name)rows.push(transformRecord('Organization',name,'domain registrar',url,'RDAP registrar entity',`Registrar is not necessarily the registrant or owner of ${domain}.`));
 }
 return rows.slice(0,TRANSFORM_LIMIT)
}
function ctCandidates(data,domain,url){
 if(!Array.isArray(data))throw Error('Certificate response must be an array');
 const seen=new Set(),rows=[];for(const rec of data.slice(0,3000)){
  for(const field of String(rec?.name_value||rec?.common_name||'').split(/[\n,]/)){
   const raw=field.trim().replace(/^\*\./,'');const name=cleanDomain(raw);if(!name||name===domain||!name.endsWith('.'+domain)||seen.has(name))continue;seen.add(name);
   rows.push(transformRecord('Domain',name,'appears in certificate',`https://crt.sh/?q=${encodeURIComponent('%.'+domain)}`,`crt.sh certificate listing ${rec.id||'unknown id'}`,`A certificate was listed for this hostname (first seen in this response ${rec.entry_timestamp||'date unspecified'}). Certificates do not prove a hostname is currently active or owned by the same party.`));
   if(rows.length>=TRANSFORM_LIMIT)return rows;
  }
 }
 return rows
}
async function runRegistration(node,kind){const domain=cleanDomain(node.label);if(!domain){toast('Invalid domain');return}
 const provider=kind==='rdap'?'RDAP':'crt.sh CT';const url=kind==='rdap'?`https://rdap.org/domain/${encodeURIComponent(domain)}`:`https://crt.sh/?q=${encodeURIComponent('%.'+domain)}&output=json`;
 transformState={provider,nodeId:node.id,url,kind,domain,rows:[]};showTransform(kind==='rdap'?'Domain registration (RDAP)':'Certificate Transparency','Review findings before they enter the graph. Browser-only access depends on the provider’s CORS policy.');
 const link=make('a','linkline','Open provider JSON response ↗');link.href=url;link.target='_blank';link.rel='noopener noreferrer';$('transformSummary').append(' ',link);
 const root=$('transformBody');root.append(make('p','subtle','Requesting public records…'));
 try{const data=await fetchPublicJSON(url);if(transformState?.domain!==domain||transformState?.kind!==kind)return;showTransformRows(kind==='rdap'?rdapCandidates(data,domain,url):ctCandidates(data,domain,url),kind==='rdap'?'Only public nameserver and registrar records are extracted. Registrant contact information is ignored.':'Up to 30 unique subdomain names from certificate records are offered for review. A certificate does not prove current DNS or ownership.');$('transformFallback').hidden=false}catch(err){if(transformState?.domain!==domain||transformState?.kind!==kind)return;failTransform(err)}
}
function parseTransformJSON(){const s=transformState;if(!s||!['rdap','ct'].includes(s.kind))return;let input=$('rawTransform').value;if(input.length>2000000){toast('JSON exceeds 2 MB');return}try{const data=JSON.parse(input);showTransformRows(s.kind==='rdap'?rdapCandidates(data,s.domain,s.url):ctCandidates(data,s.domain,s.url),'Manual JSON imported from the official provider page. Always verify the URL and response authenticity.');toast('Response parsed. Review before importing.')}catch(err){toast('Invalid response: '+err.message)}}
$('closeTransform').onclick=$('cancelTransform').onclick=closeTransform;
$('transformBack').addEventListener('click',ev=>{if(ev.target===$('transformBack'))closeTransform()});
$('commitTransform').onclick=importReviewed;$('parseTransform').onclick=parseTransformJSON;

function quickAddLead(){let raw=$('leadInput').value,lead=classifyLead(raw);if(!lead){toast('Enter a domain, URL, email, username or name');return}
  let before=project.nodes.length,node=findOrAdd(lead.type,lead.label,{x:0,y:0});
  $('leadInput').value='';select('node',node.id);refresh();if(project.nodes.length!==before)fit();toast(project.nodes.length>before?'Lead added':'Lead already exists');
}
function openModal(which,id=null){mode=which;editingId=id;$('modalTitle').textContent=(id?'Edit ':'Add ')+(which==='entity'?'entity':'connection');$('entityForm').hidden=which!=='entity';$('edgeForm').hidden=which!=='edge';$('modalback').classList.add('open');
if(which==='entity'){let n=project.nodes.find(n=>n.id===id);$('entityLabel').value=n?.label||'';$('entityType').value=n?.type||'Domain';$('entityDescription').value=n?.description||'';$('entityCitation').value=n?.citation||'';$('entityUrl').value=n?.url||'';$('entityLabel').focus()}
else{if(project.nodes.length<2){closeModal();toast('Add at least two entities to make a connection.');return}let e=project.edges.find(e=>e.id===id);for(let key of ['edgeSource','edgeTarget']){$(key).replaceChildren();for(let n of project.nodes){let opt=document.createElement('option');opt.value=n.id;opt.textContent=n.label;$(key).append(opt)}}$('edgeSource').value=e?.source||selected?.kind==='node'&&selected.id||project.nodes[0].id;$('edgeTarget').value=e?.target||project.nodes[1].id;$('edgeLabel').value=e?.label||'';$('edgeConfidence').value=e?.confidence||'Documented';$('edgeCitation').value=e?.citation||'';$('edgeUrl').value=e?.url||'';$('edgeNotes').value=e?.notes||'';$('edgeLabel').focus()}}
function closeModal(){$('modalback').classList.remove('open');mode=null;editingId=null;spawn=null}
$('entityForm').addEventListener('submit',ev=>{ev.preventDefault();let label=$('entityLabel').value.trim();if(!label)return;let existing=project.nodes.find(n=>n.id===editingId),pos=spawn||{x:(Math.random()-.5)*360,y:(Math.random()-.5)*280},n={id:existing?.id||generateId('n'),label,type:$('entityType').value,x:existing?.x??pos.x,y:existing?.y??pos.y,description:$('entityDescription').value.trim(),citation:$('entityCitation').value.trim(),url:$('entityUrl').value.trim(),externalId:existing?.externalId||''};if(n.url&&!validHttpUrl(n.url)){toast('Source URL must begin with https:// or http://');return}if(existing)Object.assign(existing,n);else project.nodes.push(n);closeModal();select('node',n.id);refresh();toast('Entity saved')});
$('edgeForm').addEventListener('submit',ev=>{ev.preventDefault();let source=$('edgeSource').value,target=$('edgeTarget').value;if(source===target){toast('Choose two different entities.');return}let label=$('edgeLabel').value.trim();if(!label)return;let old=project.edges.find(e=>e.id===editingId),e={id:old?.id||generateId('e'),source,target,label,confidence:$('edgeConfidence').value,citation:$('edgeCitation').value.trim(),url:$('edgeUrl').value.trim(),notes:$('edgeNotes').value.trim()};if(e.url&&!validHttpUrl(e.url)){toast('Evidence URL must begin with https:// or http://');return}if(old)Object.assign(old,e);else project.edges.push(e);closeModal();select('edge',e.id);refresh();toast('Connection saved')});
function download(name,body,type){let a=document.createElement('a'),u=URL.createObjectURL(new Blob([body],{type}));a.href=u;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),3000)}
function csv(rows){return rows.map(row=>row.map(x=>'"'+String(x??'').replace(/"/g,'""')+'"').join(',')).join('\r\n')+'\r\n'}
$('exportJson').onclick=()=>{download('atlas-research.json',JSON.stringify(project,null,2),'application/json');toast('Project exported')};
$('exportCsv').onclick=()=>{download('atlas-entities.csv',csv([['id','name','type','description','citation','url'],...project.nodes.map(n=>[n.id,n.label,n.type,n.description,n.citation,n.url])]),'text/csv;charset=utf-8');download('atlas-connections.csv',csv([['id','from_id','to_id','relationship','confidence','evidence_citation','evidence_url','notes'],...project.edges.map(e=>[e.id,e.source,e.target,e.label,e.confidence,e.citation,e.url,e.notes])]),'text/csv;charset=utf-8');toast('Two CSV tables exported')};
$('importButton').onclick=()=>$('importFile').click();$('importFile').onchange=async ev=>{let f=ev.target.files[0];if(!f)return;try{let loaded=decodeProject(JSON.parse(await f.text()));project=loaded;selected=null;$('search').value='';refresh();fit();toast('Project imported')}catch(error){alert('Unable to import: '+error.message)}ev.target.value=''};
$('rename').onclick=()=>{let name=prompt('Project title:',project.title);if(name&&name.trim()){project.title=name.trim().slice(0,150);refresh();toast('Project renamed')}};
$('newBlank').onclick=()=>{if(confirm('Start a blank project? Export your existing work first if you need a backup.')){project={title:'Untitled research',isDemo:false,nodes:[],edges:[],history:[]};selected=null;$('search').value='';refresh();fit();toast('Blank project created')}};
$('sample').onclick=()=>{if(confirm('Replace the current project with fictional demo data?')){project=demo();selected=null;$('search').value='';refresh();fit();toast('Demo loaded')}};
$('quickAdd').onclick=quickAddLead;$('leadInput').addEventListener('keydown',ev=>{if(ev.key==='Enter'){ev.preventDefault();quickAddLead()}});$('addEntity').onclick=()=>openModal('entity');$('addEdge').onclick=()=>openModal('edge');$('fit').onclick=$('zoomfit').onclick=fit;$('zoomin').onclick=()=>zoom(1.2);$('zoomout').onclick=()=>zoom(.83);
$('search').addEventListener('input',()=>{renderUI();draw()});$('closeModal').onclick=$('cancelEntity').onclick=$('cancelEdge').onclick=closeModal;$('modalback').addEventListener('click',ev=>{if(ev.target===$('modalback'))closeModal()});document.addEventListener('keydown',ev=>{if(ev.key==='Escape'){if(transformState)closeTransform();else if(mode)closeModal();else if(!atlasPerfSettings.focus)select(null,null)}if((ev.metaKey||ev.ctrlKey)&&ev.key==='s'){ev.preventDefault();$('exportJson').click()}});

// ============ Phase 3: durable server projects and provider adapters ============
const panel=document.createElement('section');panel.className='serverpanel';
$('projectTitle').closest('.project').insertAdjacentElement('afterend',panel);
// Keep the case catalogue available to the chooser and project permission checks.
const projectPicker=make('select','');
projectPicker.id='serverProjects';
projectPicker.hidden=true;
document.body.append(projectPicker);
const syncLabel=make('div','fineprint','Connecting to local API…');
syncLabel.id='syncState';
syncLabel.setAttribute('role','status');
document.querySelector('.brandsub').after(syncLabel);

let atlasToken='';
try { atlasToken=sessionStorage.getItem('atlas-api-token')||'' } catch {}
let atlasAccessCsrf='', atlasAccessRole='', atlasAccessName='';
const loginBox=document.createElement('div');loginBox.className='atlas-login';loginBox.hidden=true;
loginBox.innerHTML='<label id="atlasLoginLabel" for="atlasTokenField" class="fineprint">This server requires an API access token</label><input id="atlasUsername" class="input" autocomplete="username" placeholder="Your username" style="margin:8px 0;width:100%" hidden><input id="atlasTokenField" class="input" type="password" autocomplete="current-password" placeholder="Paste ATLAS_API_TOKEN" style="margin:8px 0;width:100%"><input id="atlasLoginMfaCode" class="input" autocomplete="one-time-code" maxlength="64" placeholder="Authenticator or recovery code (if enabled)" style="margin:8px 0;width:100%" hidden><button class="button" type="button" id="atlasConnect">Connect</button> <button class="button quiet" type="button" id="atlasLogout" aria-label="Sign out">Sign out</button>';
panel.append(loginBox);
const atlasTokenField=$('atlasTokenField');
function showAtlasLogin(){
 // User-mode authentication is now a separate server-gated page. The
 // about:blank fallback exists solely for historical offline browser fixtures.
 if(atlasAccessMode==='users'&&/^https?:$/.test(window.location.protocol)){
  window.location.replace('/login');return;
 }
 loginBox.hidden=false;
 const multi=atlasAccessMode==='users';
 $('atlasUsername').hidden=!multi;
 $('atlasLoginMfaCode').hidden=!multi;
 $('atlasLoginLabel').textContent=multi?'Sign in with your Atlas user account':'This server requires an API access token';
 atlasTokenField.placeholder=multi?'User password':'Paste ATLAS_API_TOKEN';
 syncStatus(multi?'Individual user login required':'Authentication required — enter your API token','#ffb47a');
}
$('atlasConnect').onclick=async()=>{
 if(atlasAccessMode==='users'){
  try{
   const response=await fetch('/api/access/login',{method:'POST',credentials:'same-origin',
      headers:{'Content-Type':'application/json','Accept':'application/json'},
      body:JSON.stringify({username:$('atlasUsername').value,password:atlasTokenField.value,code:$('atlasLoginMfaCode').value.trim()})});
   const result=await response.json().catch(()=>({}));
   if(!response.ok)throw Error(result.detail||'Sign in failed');
   atlasAccessCsrf=result.csrfToken;atlasAccessRole=result.role;atlasAccessName=result.username;
   atlasToken='';try{sessionStorage.removeItem('atlas-api-token')}catch{}
   await initializeBackend();
  }catch(error){syncStatus('Login failed: '+error.message,'#ffb47a')}
  finally{atlasTokenField.value='';$('atlasLoginMfaCode').value=''}
  return;
 }
 atlasToken=atlasTokenField.value.trim();if(!atlasToken){toast('Please enter an API token');return}
 try{sessionStorage.setItem('atlas-api-token',atlasToken)}catch{}
 initializeBackend();
};
$('atlasLogout').onclick=async()=>{
 if(atlasAccessMode==='users'&&atlasAccessCsrf){
  await fetch('/api/access/logout',{method:'POST',credentials:'same-origin',headers:{'X-Atlas-CSRF':atlasAccessCsrf}}).catch(()=>{});
 }
 atlasAccessCsrf='';atlasAccessRole='';atlasAccessName='';atlasToken='';atlasTokenField.value='';$('atlasLoginMfaCode').value='';
 try{sessionStorage.removeItem('atlas-api-token')}catch{}
 serverReady=false;syncAccountMenu();project=demo();selected=null;renderUI();draw();showAtlasLogin();
};
atlasTokenField.addEventListener('keydown',e=>{if(e.key==='Enter')$('atlasConnect').click()});

let activeProjectId=null,serverVersion=null,serverReady=false,serverConflict=false;
let desiredSnapshot=null,writeRunning=false,writePromise=Promise.resolve(),saveTimer=null;
const LOCAL_ACTIVE_KEY='atlas-research-v0.10-project-id';
function syncStatus(message,color){syncLabel.textContent=message;syncLabel.style.color=color||''}
async function api(path,opts={}){
 const writing=opts.method&&!['GET','HEAD','OPTIONS'].includes(opts.method.toUpperCase());
 const response=await fetch(path,{credentials:'same-origin',...opts,headers:{Accept:'application/json',
  ...(atlasAccessMode!=='users'&&atlasToken?{Authorization:'Bearer '+atlasToken}:{}),
  ...(atlasAccessMode==='users'&&writing&&atlasAccessCsrf?{'X-Atlas-CSRF':atlasAccessCsrf}:{}),
  ...(opts.body?{'Content-Type':'application/json'}:{}),...(opts.headers||{})}});
 const payload=await response.json().catch(()=>({}));
 if(!response.ok){
  if(response.status===401&&atlasAccessMode==='users'&&/^https?:$/.test(window.location.protocol)){
   serverReady=false;project=demo();selected=null;renderUI();draw();window.location.replace('/login');
  }
  let msg=typeof payload.detail==='string'?payload.detail:`HTTP ${response.status}`;const err=new Error(msg);err.status=response.status;throw err
 }
 return payload;
}
function scheduleServerSave(){
 if(!serverReady||serverConflict||!activeProjectId)return;
 desiredSnapshot=JSON.parse(JSON.stringify(project));
 clearTimeout(saveTimer);saveTimer=setTimeout(()=>void flushServerSave(),500);
 syncStatus('Unsaved changes…');
}
async function flushServerSave(){
 clearTimeout(saveTimer);
 if(writeRunning||!desiredSnapshot||!activeProjectId||serverConflict)return writePromise;
 const snapshot=desiredSnapshot, target=activeProjectId, version=serverVersion;desiredSnapshot=null;
 writeRunning=true;
 writePromise=(async()=>{
  try{
   const result=await api(`/api/projects/${encodeURIComponent(target)}`,{method:'PUT',body:JSON.stringify({...snapshot,version})});
   if(target===activeProjectId){serverVersion=result.version;syncStatus('Saved to database · v'+serverVersion,'#87d9bc')}
  }catch(err){
   if(err.status===409){serverConflict=true;syncStatus('Version conflict — export JSON; reload before editing','#ffb47a')}
   else{syncStatus('Database save failed — export a JSON backup','#ffb47a')}
   if(!desiredSnapshot)desiredSnapshot=snapshot;
  }finally{
   writeRunning=false;
   if(desiredSnapshot&&!serverConflict){
    // Prevent infinite retries on a disconnected backend; try again on the next edit.
    if(target===activeProjectId&&syncLabel.textContent.startsWith('Saved'))void flushServerSave();
   }
  }
 })();
 return writePromise;
}
async function settleWrites(){
 clearTimeout(saveTimer);
 if(desiredSnapshot&&!writeRunning)await flushServerSave();
 if(writeRunning)await writePromise;
 if(desiredSnapshot&&!serverConflict)await flushServerSave();
 if(serverConflict||desiredSnapshot)throw Error('Unsaved changes remain. Export JSON before switching projects.');
}
async function projectOptions(projects){
 projects=projects||await api('/api/projects');
 projectPicker.replaceChildren();
 for(const p of projects){const o=document.createElement('option');o.value=p.id;o.textContent=p.title;o.dataset.access=p.access||'';projectPicker.append(o)}
 projectPicker.value=activeProjectId;
}
async function activateServerProject(id,beforeApply){
 const [record,accessible]=await Promise.all([api(`/api/projects/${encodeURIComponent(id)}`),api('/api/projects')]);
 const nextProject=decodeProject(record);
 if(beforeApply)await beforeApply();
 serverReady=false;
 project=nextProject;selected=null;activeProjectId=record.id;serverVersion=record.version;
 closeTransform(); // Never retain provider findings across investigations.
 serverConflict=false;desiredSnapshot=null;
 if(atlasAccessMode!=='users')try{localStorage.setItem(LOCAL_ACTIVE_KEY,id)}catch{};
 $('search').value='';renderUI();resize();fit();serverReady=true;
 syncStatus('Saved to database · v'+serverVersion+(atlasAccessMode==='users'?' · '+atlasAccessName:''),'#87d9bc');
 const picked=accessible.find(item=>item.id===id);
 const readonly=atlasAccessMode==='users'&&(atlasAccessRole==='viewer'||picked?.access==='viewer');
 for(const button of ['addEntity','addEdge','quickAdd','rename','newBlank','sample','importButton']){
  $(button).disabled=readonly||(atlasAccessMode==='users'&&atlasAccessRole!=='operator'&&['newBlank','sample'].includes(button));
 }
 if(readonly)syncStatus('Read-only investigation · '+atlasAccessName,'#ffcb8a');
 await projectOptions(accessible);
}
async function newServerProject(makeDemo=false){
 try{
  await settleWrites();
  const record=await api('/api/projects',{method:'POST',body:JSON.stringify({title:makeDemo?'OSINT Network · Demo':'Untitled research',isDemo:makeDemo})});
  await activateServerProject(record.id);
  if(makeDemo){project=demo();refresh();}
  toast('New saved project created');
 }catch(err){toast('Unable to create project: '+err.message)}
}
let caseSwitchPending=false;
async function switchAtlasCase(target){
 if(caseSwitchPending||!target||target===activeProjectId)return false;
 caseSwitchPending=true;
 projectPicker.disabled=true;
 try{
  await settleWrites();
  await activateServerProject(target,settleWrites);
  return true;
 }catch(err){
  toast('Project switch blocked: '+err.message);
  throw err;
 }finally{
  projectPicker.disabled=false;
  projectPicker.value=activeProjectId;
   caseSwitchPending=false;
 }
}
projectPicker.addEventListener('change',()=>{
 const target=projectPicker.value;
 projectPicker.value=activeProjectId;
 void switchAtlasCase(target).catch(()=>{});
});
$('newBlank').onclick=()=>{if(confirm('Create a new empty database project? Your current project will be preserved.'))void newServerProject(false)};
$('sample').onclick=()=>{if(confirm('Create a new database project with fictional demo data?'))void newServerProject(true)};
// Existing JSON Import/Export buttons continue to work and can migrate Phase 2 exports.
// The editor imports into the active project, never destroys another saved project.
async function initializeBackend(){
 try{
  if(atlasAccessMode===null){
   const response=await fetch('/api/access/mode',{credentials:'same-origin'});
   const config=await response.json();atlasAccessMode=config.mode==='users'?'users':'legacy';
   if(atlasAccessMode==='users'){
    // A shared browser must never reveal a previous operator's cached graph.
    try{for(const key of [STORAGE,LEGACY_STORAGE,OLDER_STORAGE,LOCAL_ACTIVE_KEY])localStorage.removeItem(key)}catch{}
    project=demo();selected=null;renderUI();draw();
   }else{
    try{const cached=localStorage.getItem(STORAGE)||localStorage.getItem(LEGACY_STORAGE)||localStorage.getItem(OLDER_STORAGE);
      if(cached){project=decodeProject(JSON.parse(cached));renderUI();draw()}}catch{}
   }
  }
  if(atlasAccessMode==='users'&&!atlasAccessCsrf){
   const response=await fetch('/api/access/session',{credentials:'same-origin'});
   if(!response.ok){const error=Error('Individual login required');error.status=401;throw error}
   const session=await response.json();atlasAccessCsrf=session.csrfToken;
   atlasAccessRole=session.role;atlasAccessName=session.username;
   atlasToken='';try{sessionStorage.removeItem('atlas-api-token')}catch{}
  }
  syncAccountMenu();
  const list=await api('/api/projects');
  if(!list.length&&atlasAccessMode==='users'&&atlasAccessRole!=='operator'){
   loginBox.hidden=true;syncStatus('No investigations assigned. Ask the owner to grant access.','#ffb47a');return;
  }
  let wanted=null;try{wanted=localStorage.getItem(LOCAL_ACTIVE_KEY)}catch{};
  const record=list.find(p=>p.id===wanted)||list[0]||await api('/api/projects',{method:'POST',body:JSON.stringify({title:'Untitled research'})});
  await activateServerProject(record.id);loginBox.hidden=true;atlasTokenField.value='';
  try { const status=await api('/api/system/build'); $('atlasOwnerAdmin').hidden=!status.ownerPortalEnabled; }
  catch { $('atlasOwnerAdmin').hidden=true; }
 }catch(err){serverReady=false;if(err.status===401){showAtlasLogin()}else{syncStatus('Backend unavailable: launch the Python server','#ffb47a');toast('Cannot connect to the local database API')}}
}
// Reuse Phase 2's graph review interfaces with server-side, normalized transforms.
runWikidata=async function(node){
 transformState={provider:'Wikidata',nodeId:node.id,rows:[],phase:'search'};
 showTransform('Wikidata research','Select a matching identity, then review every relationship.');
 $('transformBody').append(make('p','subtle','Searching Wikidata via Atlas API…'));
 try{
  const data=await api('/api/transforms/wikidata/search',{method:'POST',body:JSON.stringify({query:node.label})});
  if(transformState?.nodeId!==node.id)return;
  showWikidataCandidates(data.matches||[],node);
 }catch(err){if(transformState?.nodeId===node.id){$('transformBody').replaceChildren(make('p','transformnote','Wikidata unavailable: '+err.message))}}
};
loadWikidataEntity=async function(node,qid,label){
 if(!/^Q\d+$/.test(qid))return;
 transformState={provider:'Wikidata',nodeId:node.id,qid,rows:[]};
 $('transformBody').replaceChildren(make('p','subtle',`Loading ${label} (${qid})…`));
 try{
  const data=await api('/api/transforms/wikidata/'+encodeURIComponent(qid));
  if(transformState?.qid!==qid)return;
  showTransformRows(data.findings||[],data.notice);
 }catch(err){if(transformState?.qid===qid){$('transformBody').replaceChildren(make('p','transformnote','Wikidata unavailable: '+err.message))}}
};
runRegistration=async function(node,kind){
 const domain=cleanDomain(node.label);if(!domain){toast('Invalid domain');return}
 const provider=kind==='rdap'?'RDAP':'crt.sh CT';
 const source=kind==='rdap'?`https://lookup.icann.org/en/lookup`:`https://crt.sh/?q=${encodeURIComponent('%.'+domain)}`;
 transformState={provider,nodeId:node.id,kind,domain,url:source,rows:[]};
 showTransform(kind==='rdap'?'Domain registration (RDAP)':'Certificate Transparency','Server-side public records. Review findings before importing.');
 const a=make('a','linkline','Open provider website ↗');a.href=source;a.target='_blank';a.rel='noopener noreferrer';$('transformSummary').append(' ',a);
 $('transformBody').append(make('p','subtle','Fetching public records through Atlas…'));
 try{
  const data=await api('/api/transforms/'+kind,{method:'POST',body:JSON.stringify({domain})});
  if(transformState?.domain!==domain||transformState?.kind!==kind)return;
  showTransformRows(data.findings||[],data.notice);$('transformFallback').hidden=true;
 }catch(err){if(transformState?.domain!==domain||transformState?.kind!==kind)return;
  $('transformBody').replaceChildren(make('p','transformnote','Provider unavailable: '+err.message+'. You can try again later.'));
  // The Phase 2 manual JSON import still works if a provider blocks access.
  $('transformFallback').hidden=false;
 }
};
fetchDNS=async function(name,type){
 const data=await api(`/api/transforms/dns?name=${encodeURIComponent(name)}&record=${encodeURIComponent(type)}`);
 return {url:`https://dns.google/resolve?name=${encodeURIComponent(name)}&type=${encodeURIComponent(type)}`,records:Array.isArray(data.Answer)?data.Answer:[]};
};
// UI begins with a backend project. A local Phase 2 JSON export can be imported with ↑ Import.

// ============ Phase 5 pilot: deterministic evidence review ============
const evidenceButton=document.createElement('button');
evidenceButton.type='button';evidenceButton.className='button quiet';
evidenceButton.textContent='Evidence review';
$('exportJson').insertAdjacentElement('beforebegin',evidenceButton);
const evidenceOverlay=document.createElement('div');
evidenceOverlay.className='modalback';evidenceOverlay.setAttribute('role','presentation');
const evidenceModal=document.createElement('section');
evidenceModal.className='modal evidence-review';
evidenceModal.setAttribute('role','dialog');
evidenceModal.setAttribute('aria-modal','true');
evidenceModal.setAttribute('aria-labelledby','evidenceTitle');
const evidenceHeader=document.createElement('div');evidenceHeader.className='modalhead';
const evidenceTitle=document.createElement('h2');evidenceTitle.className='modaltitle';
evidenceTitle.id='evidenceTitle';evidenceTitle.textContent='Evidence review';
const evidenceClose=document.createElement('button');evidenceClose.className='close';
evidenceClose.type='button';evidenceClose.setAttribute('aria-label','Close evidence review');
evidenceClose.textContent='×';
evidenceHeader.append(evidenceTitle,evidenceClose);
const evidenceContents=document.createElement('div');evidenceContents.id='evidenceContents';
evidenceContents.setAttribute('aria-live','polite');
evidenceModal.append(evidenceHeader,evidenceContents);evidenceOverlay.append(evidenceModal);
document.body.append(evidenceOverlay);
function closeEvidenceReview(){evidenceOverlay.classList.remove('open');evidenceButton.focus()}
evidenceClose.onclick=closeEvidenceReview;
evidenceOverlay.addEventListener('click',ev=>{if(ev.target===evidenceOverlay)closeEvidenceReview()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&evidenceOverlay.classList.contains('open'))closeEvidenceReview()});
function evidenceElement(tag,text,className=''){
 const el=document.createElement(tag);if(className)el.className=className;
 el.textContent=text;return el;
}
function showEvidenceReport(report){
 evidenceContents.replaceChildren();
 const summary=report.summary;
 evidenceContents.append(evidenceElement('p',
  `Saved project: ${report.title} · database version ${report.version}`, 'subtle'));
 const metrics=document.createElement('div');metrics.className='evidence-metrics';
 for(const [name,value] of [
  ['Entities',summary.entities],['Relationships',summary.relationships],
  ['Unverified',summary.unverified],['Missing sources',summary.relationshipsMissingSources],
  ['Isolated',summary.isolatedEntities],['Total review items',report.totalIssues]
 ]){
  const tile=document.createElement('div');tile.className='evidence-tile';
  tile.append(evidenceElement('strong',String(value)),evidenceElement('span',name));metrics.append(tile);
 }
 evidenceContents.append(metrics);
 evidenceContents.append(evidenceElement('p',report.methodology,'fineprint'));
 evidenceContents.append(evidenceElement('h3','Suggested research checks','evidence-section'));
 for(const recommendation of report.recommendations){
  const card=document.createElement('article');card.className='evidence-item';
  card.append(evidenceElement('strong',recommendation.title),evidenceElement('p',recommendation.detail));
  evidenceContents.append(card);
 }
 evidenceContents.append(evidenceElement('h3','Review items','evidence-section'));
 if(report.issues.length===0){evidenceContents.append(evidenceElement('p',
  'No issues detected by these checks. The underlying claims still require human verification.','fineprint'));}
 for(const issue of report.issues){
  const card=document.createElement('article');card.className='evidence-item';
  card.append(evidenceElement('strong',`${issue.severity.toUpperCase()} · ${issue.title}`));
  const labels=[issue.sourceLabel,issue.targetLabel].filter(Boolean).join(' → ');
  const subject=labels||issue.entityLabel||'Graph';
  card.append(evidenceElement('p',subject,'evidence-subject'),evidenceElement('p',issue.detail));
  card.append(evidenceElement('p','Suggested check: '+issue.action,'fineprint'));
  if(issue.edgeId)card.append(evidenceElement('small','Relationship ID: '+issue.edgeId,'fineprint'));
  else if(issue.entityId)card.append(evidenceElement('small','Entity ID: '+issue.entityId,'fineprint'));
  evidenceContents.append(card);
 }
 if(report.issuesTruncated){evidenceContents.append(evidenceElement('p',
  `Showing the first ${report.issues.length} of ${report.totalIssues} checks.`, 'fineprint'));}
}
evidenceButton.onclick=async()=>{
 evidenceOverlay.classList.add('open');evidenceContents.replaceChildren(
  evidenceElement('p','Reviewing the saved investigation…','subtle'));
 try{
  if(!serverReady||!activeProjectId)throw Error('Sign in and open a project first.');
  await settleWrites(); // Never present stale, locally unsaved changes as analyzed.
  const id=activeProjectId;
  const result=await api(`/api/projects/${encodeURIComponent(id)}/analysis`);
  if(activeProjectId!==id)throw Error('Project changed while reviewing. Please retry.');
  showEvidenceReport(result);
 }catch(err){evidenceContents.replaceChildren(evidenceElement('p',
  'Unable to review saved graph: '+err.message,'transformnote'));}
};


// ========== Phase 5.2: optional evidence-bounded AI assistance ==========
const aiButton=document.createElement('button');aiButton.type='button';aiButton.className='button quiet';aiButton.textContent='AI assistant';
evidenceButton.insertAdjacentElement('afterend',aiButton);
const aiOverlay=document.createElement('div');aiOverlay.className='modalback';aiOverlay.setAttribute('role','presentation');
const aiModal=document.createElement('section');aiModal.className='modal ai-assistant';aiModal.setAttribute('role','dialog');aiModal.setAttribute('aria-modal','true');aiModal.setAttribute('aria-labelledby','aiTitle');
const aiHeader=document.createElement('div');aiHeader.className='modalhead';
const aiTitle=document.createElement('h2');aiTitle.className='modaltitle';aiTitle.id='aiTitle';aiTitle.textContent='Research assistant';
const aiClose=document.createElement('button');aiClose.className='close';aiClose.type='button';aiClose.setAttribute('aria-label','Close research assistant');aiClose.textContent='×';
aiHeader.append(aiTitle,aiClose);
const aiNote=document.createElement('p');aiNote.className='fineprint';aiNote.textContent='Read-only · Analyzes saved graph records, not the live web. If OpenAI is enabled, relevant graph content is sent to the provider.';
const aiForm=document.createElement('form');aiForm.className='ai-form';
const aiLabel=document.createElement('label');aiLabel.className='formlabel';aiLabel.setAttribute('for','aiQuestion');aiLabel.textContent='Ask about this investigation';
const aiQuestion=document.createElement('textarea');aiQuestion.className='input';aiQuestion.id='aiQuestion';aiQuestion.maxLength=800;aiQuestion.required=true;aiQuestion.minLength=5;aiQuestion.rows=3;aiQuestion.placeholder='Which connections are weakly evidenced, and what should I verify next?';
const aiSubmit=document.createElement('button');aiSubmit.className='button primary';aiSubmit.type='submit';aiSubmit.textContent='Analyze saved graph';
aiForm.append(aiLabel,aiQuestion,aiSubmit);
const aiOutput=document.createElement('section');aiOutput.className='ai-output';aiOutput.setAttribute('aria-live','polite');
aiModal.append(aiHeader,aiNote,aiForm,aiOutput);aiOverlay.append(aiModal);document.body.append(aiOverlay);
function closeAi(){aiOverlay.classList.remove('open');aiButton.focus()}
aiClose.onclick=closeAi;aiOverlay.addEventListener('click',ev=>{if(ev.target===aiOverlay)closeAi()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&aiOverlay.classList.contains('open'))closeAi()});
function aiText(tag,text,cls){const el=document.createElement(tag);el.textContent=text;if(cls)el.className=cls;return el}
aiButton.onclick=async()=>{
 aiOverlay.classList.add('open');aiOutput.replaceChildren(aiText('p','Checking model configuration…','fineprint'));
 try{
   const cfg=await api('/api/assistant/status');
   const message=cfg.configured?`Provider: ${cfg.provider} · Model: ${cfg.model}`:'No AI provider is configured. See docs/AI_ASSISTANT.md to enable Ollama or OpenAI.';
   aiOutput.replaceChildren(aiText('p',message,'fineprint'));
   aiSubmit.disabled=!cfg.configured;
 }catch(err){aiSubmit.disabled=true;aiOutput.replaceChildren(aiText('p','Unable to check assistant: '+err.message,'fineprint'))}
 aiQuestion.focus();
};
aiForm.addEventListener('submit',async ev=>{
 ev.preventDefault();if(aiSubmit.disabled)return;
 aiSubmit.disabled=true;aiOutput.replaceChildren(aiText('p','Analyzing the latest saved graph…','subtle'));
 try{
   if(!serverReady||!activeProjectId)throw Error('Sign in and open a project first.');
   await settleWrites();
   const id=activeProjectId;
   const result=await api(`/api/projects/${encodeURIComponent(id)}/assistant`,{method:'POST',body:JSON.stringify({question:aiQuestion.value})});
   if(activeProjectId!==id)throw Error('The project changed. Please try again.');
   aiOutput.replaceChildren();
   aiOutput.append(aiText('p',`${result.provider} · ${result.model} · graph v${result.graphVersion}`,'fineprint'));
   if(result.partialGraph)aiOutput.append(aiText('p','Note: This is an analysis of a limited graph excerpt. Narrow your question or split large investigations.','ai-warning'));
   aiOutput.append(aiText('div',result.answer,'ai-answer'));
   const refs=Array.isArray(result.references)?result.references:[];
   aiOutput.append(aiText('h3',`Referenced graph records (${refs.length})`,'evidence-section'));
   if(!refs.length)aiOutput.append(aiText('p','No matching graph reference tags were found in the answer. Treat it as unsupported until checked.','ai-warning'));
   for(const r of refs){
    const section=document.createElement('article');section.className='evidence-item';
    section.append(aiText('strong',`[${r.ref}] ${r.from} — ${r.relationship} → ${r.to}`));
    section.append(aiText('p',`Confidence label: ${r.confidence} · ${r.citation||'No citation recorded'}`,'fineprint'));
    if(/^https:\/\//i.test(r.url||'')){
      const a=document.createElement('a');a.href=r.url;a.target='_blank';a.rel='noopener noreferrer';a.textContent='Open source record ↗';section.append(a);
    }
    aiOutput.append(section);
   }
   aiOutput.append(aiText('p',result.note,'fineprint'));
 }catch(err){aiOutput.replaceChildren(aiText('p','Assistant error: '+err.message,'ai-warning'))}
 finally{aiSubmit.disabled=false}
});


// ============ Phase 5.3: navigation tools and evidence dashboard ============
let atlasTypeFilterValue='All';
const atlasTypeWrap=document.createElement('div');atlasTypeWrap.className='atlas-filter';
const atlasTypeLabel=document.createElement('label');atlasTypeLabel.setAttribute('for','atlasTypeFilter');atlasTypeLabel.textContent='FILTER ENTITY TYPE';
const atlasTypeSelect=document.createElement('select');atlasTypeSelect.id='atlasTypeFilter';atlasTypeSelect.className='input';
for(const type of ['All',...Object.keys(TYPES)]){const option=document.createElement('option');option.value=type;option.textContent=type==='All'?'All entity types':type;atlasTypeSelect.append(option)}
atlasTypeWrap.append(atlasTypeLabel,atlasTypeSelect);$('search').insertAdjacentElement('afterend',atlasTypeWrap);
atlasTypeSelect.onchange=()=>{atlasTypeFilterValue=atlasTypeSelect.value;renderUI()};
const atlasSearchHint=document.createElement('div');atlasSearchHint.className='atlas-kbd-hint';atlasSearchHint.textContent='/ Search entities  ·  ⌘/Ctrl K Actions  ·  F Fit graph';
atlasTypeWrap.insertAdjacentElement('afterend',atlasSearchHint);
const atlasHealth=document.createElement('section');atlasHealth.className='atlas-health';
atlasHealth.setAttribute('aria-label','Evidence coverage');
atlasHealth.innerHTML='<div class="atlas-health-head"><span>EVIDENCE COVERAGE</span><strong id="atlasCoverage">—</strong></div><div class="atlas-meter"><div class="atlas-meter-fill" id="atlasCoverageBar"></div></div><div class="atlas-health-note" id="atlasCoverageNote">Only cited relationships count as sourced.</div>';
document.querySelector('.stats').insertAdjacentElement('afterend',atlasHealth);
const atlasHud=document.createElement('div');atlasHud.className='atlas-hud';
atlasHud.innerHTML='<div class="hud-eyebrow">ATLAS // GRAPH ENGINE</div><div class="hud-status" id="atlasHudStatus">NETWORK · 100% ZOOM</div><div class="hud-legend" aria-label="Evidence confidence legend"><span class="hud-key"><i class="hud-dash"></i> Documented</span><span class="hud-key"><i class="hud-dash probable"></i> Probable</span><span class="hud-key"><i class="hud-dash unverified"></i> Unverified</span></div>';
$('canvaswrap').append(atlasHud);
const atlasMini=document.createElement('div');atlasMini.className='atlas-minimap';atlasMini.title='Click to navigate the network';
const atlasMiniCanvas=document.createElement('canvas');atlasMiniCanvas.setAttribute('aria-label','Graph overview minimap');
atlasMini.append(atlasMiniCanvas);$('canvaswrap').append(atlasMini);
const atlasMiniContext=atlasMiniCanvas.getContext('2d');
let atlasMiniMap=null;
function atlasRenderMinimap(){
 const bounds=atlasMiniCanvas.getBoundingClientRect();const w=Math.max(1,Math.round(bounds.width)),h=Math.max(1,Math.round(bounds.height));
 if(atlasMiniCanvas.width!==w||atlasMiniCanvas.height!==h){atlasMiniCanvas.width=w;atlasMiniCanvas.height=h}
 const c=atlasMiniContext;c.clearRect(0,0,w,h);c.fillStyle='#071522';c.fillRect(0,0,w,h);
 if(!project?.nodes?.length){atlasMiniMap=null;return}
 const minX=Math.min(...project.nodes.map(n=>n.x)),maxX=Math.max(...project.nodes.map(n=>n.x));
 const minY=Math.min(...project.nodes.map(n=>n.y)),maxY=Math.max(...project.nodes.map(n=>n.y));
 const pad=24,scale=Math.min((w-18)/Math.max(120,maxX-minX+2*pad),(h-36)/Math.max(120,maxY-minY+2*pad));
 const ox=(w-(maxX-minX)*scale)/2-minX*scale,oy=(h-(maxY-minY)*scale)/2-minY*scale+8;
 atlasMiniMap={scale,ox,oy};
 c.lineWidth=1;
 for(const edge of project.edges){const a=project.nodes.find(n=>n.id===edge.source),b=project.nodes.find(n=>n.id===edge.target);if(!a||!b)continue;c.strokeStyle=edge.confidence==='Unverified'?'#a16d50':'#375e70';c.beginPath();c.moveTo(a.x*scale+ox,a.y*scale+oy);c.lineTo(b.x*scale+ox,b.y*scale+oy);c.stroke()}
 for(const node of project.nodes){c.beginPath();c.arc(node.x*scale+ox,node.y*scale+oy,selected?.kind==='node'&&selected.id===node.id?3.8:2.3,0,Math.PI*2);c.fillStyle=selected?.kind==='node'&&selected.id===node.id?'#effffb':TYPES[node.type]||'#62c4d1';c.fill()}
 const x=(-view.x/view.scale)*scale+ox,y=(-view.y/view.scale)*scale+oy;
 c.strokeStyle='#55dbd2';c.lineWidth=1;c.strokeRect(x,y,stage.w/view.scale*scale,stage.h/view.scale*scale);
}
atlasMiniCanvas.addEventListener('click',ev=>{if(!atlasMiniMap)return;const r=atlasMiniCanvas.getBoundingClientRect();const x=(ev.clientX-r.left-atlasMiniMap.ox)/atlasMiniMap.scale,y=(ev.clientY-r.top-atlasMiniMap.oy)/atlasMiniMap.scale;view.x=stage.w/2-x*view.scale;view.y=stage.h/2-y*view.scale;draw()});
function atlasFocusNode(node){if(!node)return;view.x=stage.w/2-node.x*view.scale;view.y=stage.h/2-node.y*view.scale;draw()}
function atlasRefreshCoverage(){
 const edges=project?.edges||[],sourced=edges.filter(e=>Boolean(String(e.url||'').trim()||String(e.citation||'').trim())).length;
 const rate=edges.length?Math.round(100*sourced/edges.length):0;
 $('atlasCoverage').textContent=edges.length?`${rate}%`:'—';$('atlasCoverageBar').style.width=(edges.length?rate:0)+'%';
 $('atlasCoverageNote').textContent=edges.length?`${sourced} / ${edges.length} relationships have a citation or source URL. This measures documentation, not truth.`:'Add connections to see source coverage.';
}
const atlasOriginalRenderUI=renderUI;
renderUI=function(){atlasOriginalRenderUI();atlasRefreshCoverage()};
const atlasOriginalDraw=draw;
draw=function(){atlasOriginalDraw();const label=selected?.kind==='node'?project.nodes.find(n=>n.id===selected.id)?.label:selected?.kind==='edge'?project.edges.find(e=>e.id===selected.id)?.label:null;const text=label?label.length>26?label.slice(0,25)+'…':label:'NETWORK';$('atlasHudStatus').textContent=`${text}  ·  ${Math.round(view.scale*100)}% ZOOM`;atlasRenderMinimap()};
const atlasCmdButton=document.createElement('button');atlasCmdButton.type='button';atlasCmdButton.className='button quiet atlas-command-trigger';atlasCmdButton.innerHTML='⌕ Actions <kbd>⌘ K</kbd>';atlasCmdButton.title='Open command palette (Ctrl/⌘ + K)';
$('fit').insertAdjacentElement('afterend',atlasCmdButton);
const atlasCmdOverlay=document.createElement('div');atlasCmdOverlay.className='modalback';
atlasCmdOverlay.innerHTML='<section class="modal atlas-command" role="dialog" aria-modal="true" aria-labelledby="atlasCommandTitle"><div class="modalhead"><h2 class="modaltitle" id="atlasCommandTitle">⌕ Command center</h2><button class="close" type="button" id="atlasCmdClose" aria-label="Close command center">×</button></div><input id="atlasCommandSearch" class="input" placeholder="Search an action…" aria-label="Search application actions"><div id="atlasCommandList" class="atlas-command-list"></div><div class="atlas-kbd-hint">Enter to run the first result · Esc to close</div></section>';
document.body.append(atlasCmdOverlay);
const atlasCmdSearch=$('atlasCommandSearch'),atlasCmdList=$('atlasCommandList');let atlasRestoreFocus=null;
const atlasCommands=[
 {name:'Find an entity',help:'Search and navigate the graph',action:()=>{$('search').focus();$('search').select()}},
 {name:'Add entity',help:'Create a node',action:()=>$('addEntity').click()},
 {name:'Add relationship',help:'Connect two entities',action:()=>$('addEdge').click()},
 {name:'Fit graph',help:'Show the whole network',action:()=>fit()},
 {name:'Evidence review',help:'Audit source coverage',action:()=>evidenceButton.click()},
 {name:'AI research assistant',help:'Explain evidence in the saved graph',action:()=>aiButton.click()},
 {name:'Export JSON',help:'Download an investigation backup',action:()=>$('exportJson').click()},
 {name:'Import JSON',help:'Import an investigation file',action:()=>$('importButton').click()}
];
function atlasRenderCommands(){const q=atlasCmdSearch.value.toLowerCase().trim();atlasCmdList.replaceChildren();const commands=atlasCommands.filter(c=>(c.name+' '+c.help).toLowerCase().includes(q));if(!commands.length){const empty=document.createElement('p');empty.className='fineprint';empty.textContent='No matching actions';atlasCmdList.append(empty)}for(const command of commands){const button=document.createElement('button');button.type='button';button.className='atlas-command-item';const title=document.createElement('span');title.textContent=command.name;const desc=document.createElement('small');desc.textContent=command.help;button.append(title,desc);button.onclick=()=>{atlasCloseCommands();command.action()};atlasCmdList.append(button)}}
function atlasOpenCommands(){atlasRestoreFocus=document.activeElement;atlasCmdSearch.value='';atlasRenderCommands();atlasCmdOverlay.classList.add('open');atlasCmdSearch.focus()}
function atlasCloseCommands(){atlasCmdOverlay.classList.remove('open');if(atlasRestoreFocus?.isConnected)atlasRestoreFocus.focus();else atlasCmdButton.focus()}
atlasCmdButton.addEventListener('click',atlasOpenCommands);$('atlasCmdClose').onclick=atlasCloseCommands;
atlasCmdOverlay.addEventListener('click',ev=>{if(ev.target===atlasCmdOverlay)atlasCloseCommands()});
atlasCmdSearch.oninput=atlasRenderCommands;
atlasCmdSearch.addEventListener('keydown',ev=>{if(ev.key==='Enter'){const first=atlasCmdList.querySelector('button');if(first){ev.preventDefault();first.click()}}});
document.addEventListener('keydown',ev=>{
 const target=ev.target,typing=target?.matches?.('input, textarea, select, [contenteditable]');
 if((ev.metaKey||ev.ctrlKey)&&ev.key.toLowerCase()==='k'){ev.preventDefault();if(atlasCmdOverlay.classList.contains('open'))atlasCloseCommands();else atlasOpenCommands();return}
 if(ev.key==='Escape'&&atlasCmdOverlay.classList.contains('open')){ev.preventDefault();atlasCloseCommands();return}
 if(typing||ev.altKey||ev.ctrlKey||ev.metaKey||ev.shiftKey)return;
 if(ev.key==='/'){ev.preventDefault();$('search').focus();return}
 if(ev.key.toLowerCase()==='f'&&!document.querySelector('.modalback.open')){fit()}
});


// ── Phase 5.4: refined professional intelligence workstation ───────────
// Primary navigation always executes an existing supported action.
const atlasNav=document.createElement('nav');atlasNav.className='atlas-primary-nav';atlasNav.setAttribute('aria-label','Primary');
const atlasNavigation=[
 {label:'Graph',fn:()=>{$('graph').focus();fit()},active:true},
 {label:'Evidence',fn:()=>evidenceButton.click()},
 {label:'Assistant',fn:()=>aiButton.click()},
 {label:'Actions',fn:()=>atlasOpenCommands()}
];
for(const item of atlasNavigation){const button=document.createElement('button');button.type='button';button.textContent=item.label;if(item.active){button.classList.add('active');button.setAttribute('aria-current','page')}button.onclick=item.fn;atlasNav.append(button)}
document.querySelector('.top').insertBefore(atlasNav,document.querySelector('.topbar'));
const atlasStage=document.createElement('div');atlasStage.className='atlas-stage-head';
const atlasStageLeft=document.createElement('div');atlasStageLeft.className='atlas-stage-left';
atlasStageLeft.innerHTML='<div class="atlas-stage-name">Graph: <strong id="atlasStageProject">Investigation</strong></div><div class="atlas-stage-sub">ENTITY RELATIONSHIP NETWORK · INTERACTIVE CANVAS</div>';
const atlasStageRight=document.createElement('div');atlasStageRight.className='atlas-stage-right';
const atlasLayout=document.createElement('select');atlasLayout.className='input atlas-stage-layout';atlasLayout.id='atlasLayout';atlasLayout.setAttribute('aria-label','Arrange graph nodes');
for(const [value,label] of [['manual','Manual layout'],['radial','Radial layout'],['grid','Grid layout'],['hierarchy','Hierarchy layout']]){const o=document.createElement('option');o.value=value;o.textContent=label;atlasLayout.append(o)}
atlasStageRight.append(atlasLayout);
for(const id of ['addEntity','addEdge']){const el=$(id);el.style.display='inline-flex';atlasStageRight.append(el)}
atlasStage.append(atlasStageLeft,atlasStageRight);$('canvaswrap').append(atlasStage);
const atlasOverview=document.createElement('section');atlasOverview.className='atlas-mini-wrapper';atlasOverview.innerHTML='<div class="atlas-mini-heading">Graph overview</div>';
atlasOverview.append(atlasMini);atlasHealth.insertAdjacentElement('afterend',atlasOverview);

// Details / Evidence / Connections: no duplicated or speculative facts.
const atlasInspector=document.querySelector('.inspector');
const atlasInspectorTabs=document.createElement('div');atlasInspectorTabs.className='atlas-inspect-tabs';atlasInspectorTabs.setAttribute('role','tablist');atlasInspectorTabs.setAttribute('aria-label','Entity inspector views');
let atlasActiveTab='overview';
const atlasDetails=$('details');atlasDetails.classList.add('atlas-details-panel');
const atlasEvidencePanel=document.createElement('section');atlasEvidencePanel.className='atlas-altpanel';atlasEvidencePanel.id='atlasInspectorEvidence';
const atlasLinksPanel=document.createElement('section');atlasLinksPanel.className='atlas-altpanel';atlasLinksPanel.id='atlasInspectorConnections';
for(const [key,label] of [['overview','Details'],['evidence','Evidence'],['connections','Connections']]){
 const tab=document.createElement('button');tab.type='button';tab.textContent=label;tab.dataset.tab=key;tab.setAttribute('role','tab');tab.onclick=()=>atlasSwitchTab(key);atlasInspectorTabs.append(tab);
}
atlasDetails.insertAdjacentElement('beforebegin',atlasInspectorTabs);atlasDetails.insertAdjacentElement('afterend',atlasEvidencePanel);atlasEvidencePanel.insertAdjacentElement('afterend',atlasLinksPanel);
function atlasSwitchTab(tab){atlasActiveTab=tab;for(const t of atlasInspectorTabs.children){const active=t.dataset.tab===tab;t.classList.toggle('active',active);t.setAttribute('aria-selected',active?'true':'false')}
 atlasDetails.classList.toggle('hidden',tab!=='overview');atlasEvidencePanel.classList.toggle('active',tab==='evidence');atlasLinksPanel.classList.toggle('active',tab==='connections');
}
function atlasProof(parent,label,citation,url,confidence){const row=document.createElement('div');row.className='atlas-proof';const title=document.createElement('strong');title.textContent=label;row.append(title);
 const small=document.createElement('small');small.textContent=confidence?`Confidence: ${confidence}`:'Recorded source';row.append(small);
 const detail=document.createElement('div');detail.textContent=citation||'No citation recorded';row.append(detail);
 if(validHttpUrl(url)){const link=document.createElement('a');link.textContent='Open source ↗';link.target='_blank';link.rel='noopener noreferrer';link.href=url;row.append(link)}parent.append(row)}
function atlasRenderInspector(){atlasEvidencePanel.replaceChildren();atlasLinksPanel.replaceChildren();
 const n=selected?.kind==='node'?project.nodes.find(v=>v.id===selected.id):null;
 const e=selected?.kind==='edge'?project.edges.find(v=>v.id===selected.id):null;
 if(n){atlasProof(atlasEvidencePanel,n.label,n.citation,n.url);
  const related=project.edges.filter(x=>x.source===n.id||x.target===n.id);
  for(const link of related){const other=project.nodes.find(x=>x.id===(link.source===n.id?link.target:link.source));if(!other)continue;
   atlasProof(atlasEvidencePanel,`${link.label} · ${other.label}`,link.citation,link.url,link.confidence);
   const b=document.createElement('button');b.className='relation';b.textContent=`${link.label} · ${other.label}`;b.onclick=()=>select('edge',link.id);atlasLinksPanel.append(b)}
 }else if(e){atlasProof(atlasEvidencePanel,e.label,e.citation,e.url,e.confidence);
  for(const key of ['source','target']){const node=project.nodes.find(n=>n.id===e[key]);if(!node)continue;const b=document.createElement('button');b.className='relation';b.textContent=`${key==='source'?'From':'To'} · ${node.label}`;b.onclick=()=>select('node',node.id);atlasLinksPanel.append(b)}
 }else{atlasEvidencePanel.append(make('p','atlas-empty','Select an entity or relationship to inspect its evidence.'));atlasLinksPanel.append(make('p','atlas-empty','Connections will appear after you select a graph item.'))}
 if(n&&(!n.citation&&!n.url)&&!project.edges.some(x=>x.source===n.id||x.target===n.id)){atlasEvidencePanel.append(make('p','atlas-empty','No source evidence has been recorded for this entity.'))}
 if(atlasLinksPanel.childElementCount===0)atlasLinksPanel.append(make('p','atlas-empty','No relationships yet.'));
 atlasSwitchTab(atlasActiveTab);
}

// Investigation analytics use the existing graph and research history.
const atlasSummaryButton=make('button','button','Investigation summary');
atlasSummaryButton.type='button';
atlasSummaryButton.setAttribute('aria-controls','atlasInvestigationSummary');
atlasSummaryButton.setAttribute('aria-expanded','false');
const atlasSummary=make('section','atlas-investigation-summary');
atlasSummary.id='atlasInvestigationSummary';
atlasSummary.setAttribute('aria-label','Investigation summary');
atlasSummary.hidden=true;
const atlasSummarySection=make('select','input');
atlasSummarySection.setAttribute('aria-label','Summary section');
for(const label of ['Overview','Entity breakdown','Relationship confidence','Research activity']){
 atlasSummarySection.add(new Option(label));
}
const atlasSummaryBody=make('div','atlas-summary-body');
atlasSummary.append(atlasSummarySection,atlasSummaryBody);
atlasHud.append(atlasSummary);
atlasHud.prepend(atlasSummaryButton);
function atlasToggleSummary(open){
 atlasSummary.hidden=!open;
 atlasSummaryButton.setAttribute('aria-expanded',String(open));
 if(open){atlasRenderBottom();atlasSummarySection.focus({preventScroll:true})}
 else atlasSummaryButton.focus({preventScroll:true});
}
atlasSummaryButton.onclick=()=>atlasToggleSummary(atlasSummary.hidden);
atlasSummarySection.onchange=()=>atlasRenderBottom();
function atlasSummaryTable(headers,rows){
 const table=make('table','atlas-summary-table');
 const header=table.createTHead().insertRow();
 for(const title of headers){const cell=make('th','',title);cell.scope='col';header.append(cell)}
 const body=table.createTBody();
 for(const values of rows){
  const row=body.insertRow();
  for(const value of values)row.insertCell().append(value);
 }
 atlasSummaryBody.append(table);
}
function atlasRenderBottom(){
 if(atlasSummary.hidden)return;
 atlasSummaryBody.replaceChildren();
 const nodes=project.nodes||[],edges=project.edges||[];
 const share=(count,total)=>total?Math.round(count*100/total)+'%':'—';
 const section=atlasSummarySection.value;
 if(section==='Overview'){
  const sourced=edges.filter(e=>String(e.citation||'').trim()||String(e.url||'').trim()).length;
  atlasSummaryTable(['Metric','Value'],[
   ['Entities',String(nodes.length)],['Relationships',String(edges.length)],
   ['Sourced relationships',String(sourced)],['Evidence coverage',share(sourced,edges.length)]]);
  return;
 }
 if(section==='Entity breakdown'){
  const counts=new Map();
  for(const node of nodes)counts.set(node.type,(counts.get(node.type)||0)+1);
  atlasSummaryTable(['Entity type','Count','Share'],[...counts]
   .sort((a,b)=>b[1]-a[1]).map(([type,count])=>[type,String(count),share(count,nodes.length)]));
  return;
 }
 if(section==='Relationship confidence'){
  const counts={Documented:0,Probable:0,Unverified:0};
  for(const edge of edges)if(Object.hasOwn(counts,edge.confidence))counts[edge.confidence]++;
  atlasSummaryTable(['Confidence','Count','Share','Line'],Object.entries(counts).map(([kind,count])=>
   [kind,String(count),share(count,edges.length),make('span','hud-dash '+kind.toLowerCase())]));
  return;
 }
 const atlasHistoryBody=atlasSummaryBody;
 const history=(project.history||[]).slice(-3).reverse();
 if(!history.length)atlasHistoryBody.append(make('div','atlas-empty','No recorded transform imports. Run a research transform to populate this activity log.'));
 for(const entry of history){const row=document.createElement('div');row.className='atlas-history-row';const marker=document.createElement('span');marker.className='atlas-history-marker';const info=document.createElement('div');const title=document.createElement('div');title.textContent=`${entry.provider||'Research transform'} · ${entry.count||0} imported`;const subtitle=document.createElement('span');subtitle.className='atlas-history-date';const parsed=new Date(entry.at||'');subtitle.textContent=`${entry.subject||'Unknown subject'}${Number.isNaN(parsed.getTime())?'':' · '+parsed.toLocaleDateString()}`;info.append(title,subtitle);row.append(marker,info);atlasHistoryBody.append(row)}
}

function atlasArrange(which){const nodes=project.nodes;if(!nodes.length)return;const n=nodes.length;
 if(which==='grid'){const cols=Math.ceil(Math.sqrt(n*1.5));nodes.forEach((node,i)=>{node.x=(i%cols-(cols-1)/2)*205;node.y=(Math.floor(i/cols)-(Math.ceil(n/cols)-1)/2)*114})}
 if(which==='radial'){const degree=new Map(nodes.map(n=>[n.id,0]));for(const edge of project.edges){degree.set(edge.source,(degree.get(edge.source)||0)+1);degree.set(edge.target,(degree.get(edge.target)||0)+1)}const sorted=[...nodes].sort((a,b)=>(degree.get(b.id)||0)-(degree.get(a.id)||0));sorted[0].x=0;sorted[0].y=0;const ringCount=Math.max(1,sorted.length-1);sorted.slice(1).forEach((node,i)=>{const angle=2*Math.PI*i/ringCount-Math.PI/2;const radius=Math.max(210,Math.min(950,ringCount*35));node.x=Math.cos(angle)*radius;node.y=Math.sin(angle)*radius})}
 if(which==='hierarchy'){const degree=new Map(nodes.map(n=>[n.id,0]));const adj=new Map(nodes.map(n=>[n.id,[]]));for(const edge of project.edges){if(adj.has(edge.source)&&adj.has(edge.target)){adj.get(edge.source).push(edge.target);adj.get(edge.target).push(edge.source);degree.set(edge.source,(degree.get(edge.source)||0)+1);degree.set(edge.target,(degree.get(edge.target)||0)+1)}}const root=[...nodes].sort((a,b)=>(degree.get(b.id)||0)-(degree.get(a.id)||0))[0];const levels=new Map([[root.id,0]]);const queue=[root.id];while(queue.length){const id=queue.shift();for(const other of adj.get(id)){if(!levels.has(other)){levels.set(other,levels.get(id)+1);queue.push(other)}}}const max=Math.max(...levels.values());for(const node of nodes)if(!levels.has(node.id))levels.set(node.id,max+1);const rows=new Map();for(const node of nodes){const level=levels.get(node.id);if(!rows.has(level))rows.set(level,[]);rows.get(level).push(node)}for(const [level,row] of rows){row.forEach((node,i)=>{node.x=(i-(row.length-1)/2)*190;node.y=(level-(rows.size-1)/2)*160})}}
 refresh();fit();toast(`${which[0].toUpperCase()+which.slice(1)} layout applied and saved`);
}
atlasLayout.onchange=()=>{const which=atlasLayout.value;atlasLayout.value='manual';if(which==='manual')return;if(!confirm(`Arrange the current graph using the ${which} layout? This will save new node positions.`))return;atlasArrange(which)};
// Keep analytics and inspector synchronized with all graph mutations and project switches.
const atlasPremiumRenderUI=renderUI;
renderUI=function(){atlasPremiumRenderUI();$('atlasStageProject').textContent=project?.title||'Untitled research';atlasRenderBottom();atlasRenderInspector()};
// Soft circular icon treatment: retained canvas hit targets and labels.


// ── v0.10 Luminous Intelligence: high-fidelity workbench ───────────────
const atlasLuminousWorld=document.createElement('div');atlasLuminousWorld.className='atlas-world-map';atlasLuminousWorld.setAttribute('aria-hidden','true');
atlasLuminousWorld.innerHTML=`<svg viewBox="0 0 1200 640" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid meet"><defs><pattern id="world-dots" width="8" height="8" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.45" fill="#1683ad"/></pattern></defs>
<path d="M80 110 L138 70 195 58 235 87 259 131 216 162 205 207 174 224 164 273 126 286 99 249 83 198 63 162 Z M200 253 L233 266 243 315 224 373 205 398 191 471 166 496 148 451 157 407 137 365 148 309 Z M300 83 L354 66 382 99 365 133 341 136 318 126 Z M470 116 L518 74 610 60 668 81 716 62 791 73 840 96 920 85 986 116 1048 115 1092 171 1068 209 1005 220 960 258 893 247 853 208 812 222 774 198 715 215 672 188 620 205 588 182 536 187 496 168 Z M553 221 L619 227 656 273 632 323 611 395 573 453 546 444 513 362 526 299 Z M944 375 L1008 352 1068 379 1092 427 1062 474 999 479 953 444 Z M1103 511 L1128 506 1137 525 1107 534 Z" fill="url(#world-dots)" opacity=".86"/><circle cx="622" cy="326" r="215" fill="none" stroke="#1388b6" opacity=".2" stroke-width="1"/><circle cx="622" cy="326" r="300" fill="none" stroke="#1388b6" opacity=".1" stroke-width="1"/></svg>`;
$('canvaswrap').insertBefore(atlasLuminousWorld,$('graph'));
// Top-level navigation uses real, already-supported features.
atlasNav.replaceChildren();
const atlasNavActions=[
 ['⌘','Graph',()=>{fit();$('graph').focus()}],
 ['▱','Evidence',()=>evidenceButton.click()],
 ['✧','AI Assistant',()=>aiButton.click()],
 ['⟡','Transforms',()=>{if(selected?.kind==='node'){$('details').scrollIntoView({block:'nearest'});toast('Select a passive transform from the entity inspector.')}else{toast('Select an entity to run a research transform.')}}],
 ['⇩','Exports',()=>$('exportJson').click()]
];
for(const [glyph,label,fn] of atlasNavActions){const b=document.createElement('button');b.type='button';b.textContent=glyph+'  '+label;if(label==='Graph'){b.className='active';b.setAttribute('aria-current','page')}b.onclick=fn;atlasNav.append(b)}
// Preserve the existing export and review buttons but keep the top bar visually quiet.
evidenceButton.classList.add('atlas-utility-only');aiButton.classList.add('atlas-utility-only');
const atlasBrandCaption=document.querySelector('.brandsub');atlasBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · v0.10';
atlasCmdButton.innerHTML='⌕  Command palette… <kbd>⌘ K</kbd>';

const atlasSideNav=document.createElement('section');atlasSideNav.className='atlas-side-nav';atlasSideNav.setAttribute('aria-label','Investigation sections');
const atlasNavCounts={};
function atlasIcon(name,size=17){const NS='http://www.w3.org/2000/svg';const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width',size);svg.setAttribute('height',size);svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.6');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
 const paths={entity:'<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',relationship:'<circle cx="5" cy="5" r="2"/><circle cx="19" cy="8" r="2"/><circle cx="8" cy="19" r="2"/><path d="M7 6l10 2M18 10L9 17M6 7l2 10"/>',evidence:'<path d="M12 2l8 4v6c0 5-4 8-8 10C8 20 4 17 4 12V6z"/><path d="m9 12 2 2 4-4"/>',source:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',arrow:'<path d="m9 6 6 6-6 6"/>'};svg.innerHTML=paths[name]||paths.source;return svg}
for(const [key,label,iconName,callback] of [
 ['entities','Entities','entity',()=>{$('search').focus();$('search').select()}],
 ['relationships','Relationships','relationship',()=>{if(selected?.kind==='node')atlasSwitchTab('connections');else fit();toast('Select a node to inspect its relationships.')}],
 ['evidence','Evidence','evidence',()=>evidenceButton.click()],
 ['sources','Sources','source',()=>{if(selected)atlasSwitchTab('evidence');else evidenceButton.click()}]
]){const b=document.createElement('button');b.className='atlas-side-action'+(key==='entities'?' active':'');b.type='button';b.append(atlasIcon(iconName),document.createElement('span'),document.createElement('small'));b.children[1].textContent=label;b.children[2].textContent='—';b.onclick=()=>{for(const item of atlasSideNav.children)item.classList.remove('active');b.classList.add('active');callback()};atlasSideNav.append(b);atlasNavCounts[key]=b.children[2]}
document.querySelector('.sidebar .project').insertAdjacentElement('afterend',atlasSideNav);
const atlasCounts=$('typeCounts');const atlasTypesHeading=atlasCounts.previousElementSibling;const atlasTypeAnchor=$('entityList');
if(atlasTypesHeading?.classList.contains('sectionhead')){atlasTypesHeading.id='atlasEntityTypesHeading';atlasTypeAnchor.insertAdjacentElement('beforebegin',atlasTypesHeading);}
atlasTypeAnchor.insertAdjacentElement('beforebegin',atlasCounts);
atlasCounts.insertAdjacentElement('afterend',atlasOverview);
// Give the minimap a persistent footer while investigative controls scroll independently.
const atlasSidebar=document.querySelector('.sidebar');const atlasSidebarScroll=document.createElement('div');atlasSidebarScroll.className='atlas-sidebar-scroll';
for(const child of [...atlasSidebar.children])if(child!==atlasOverview)atlasSidebarScroll.append(child);atlasSidebar.replaceChildren(atlasSidebarScroll,atlasOverview);
const atlasGraphTypeLabel=document.createElement('span');atlasGraphTypeLabel.className='atlas-toolbar-label';atlasGraphTypeLabel.textContent='◇ Network';atlasStageLeft.insertAdjacentElement('afterbegin',atlasGraphTypeLabel);
const atlasDisplayMode=atlasStageRight.querySelector('#atlasLayout');for(const opt of atlasDisplayMode.options){if(opt.value==='manual')opt.textContent='Layout: Manual';else opt.textContent='Layout: '+opt.textContent.replace(' layout','')}
// Update the network stage controls; the underlying actions remain the original app handlers.
const atlasHero=document.createElement('section');atlasHero.className='atlas-inspector-hero';
atlasHero.innerHTML='<div id="atlasHeroIcon" class="atlas-hero-icon">◇</div><div><div id="atlasHeroName" class="atlas-hero-label">Select an entity</div><div id="atlasHeroType" class="atlas-hero-type">Investigate the network</div></div>';
atlasInspectorTabs.insertAdjacentElement('beforebegin',atlasHero);
const atlasRightCoverage=document.createElement('section');atlasRightCoverage.className='atlas-evidence-card';
atlasRightCoverage.innerHTML='<div class="atlas-evidence-title">Evidence coverage <span title="Sourced means a citation or URL is recorded; it does not verify a claim.">ⓘ</span></div><div class="atlas-evidence-row"><div class="atlas-evidence-ring" id="atlasRightRing"><strong id="atlasRightPercent">—</strong></div><div class="atlas-evidence-copy" id="atlasRightCoverageLabel">Select a node to see its supported relationships.<small>Coverage counts citations and URLs, not truth.</small></div></div>';
const atlasRelatedActions=document.createElement('section');atlasRelatedActions.className='atlas-related-card';atlasRelatedActions.innerHTML='<div class="atlas-actions-title">Related actions</div>';
const atlasResearchTools=document.createElement('details');atlasResearchTools.id='atlasResearchTools';atlasResearchTools.className='atlas-research-tools';atlasResearchTools.innerHTML='<summary>Research transforms &amp; advanced actions</summary><div class="atlas-research-tools-inner"></div>';
for(const [label,glyph,func] of [
 ['View supporting evidence','evidence',()=>{if(selected)atlasSwitchTab('evidence');else evidenceButton.click()}],
 ['Run AI research analysis','source',()=>aiButton.click()],
 ['Find related entities','relationship',()=>{if(selected)atlasSwitchTab('connections');else toast('Select an entity first.')}],
 ['Run passive research transforms','source',()=>{if(selected?.kind==='node'){atlasResearchTools.open=true;atlasResearchTools.scrollIntoView({block:'nearest'});}else toast('Select an entity to run research transforms.')}],
 ['Add relationship','relationship',()=>$('addEdge').click()],
 ['Edit selected entity','entity',()=>{if(selected?.kind==='node')openModal('entity',selected.id);else toast('Select an entity to edit.')}]
]){const b=document.createElement('button');b.type='button';b.className='atlas-action-button';b.append(atlasIcon(glyph,15),document.createElement('span'));b.lastChild.textContent=label;b.append(atlasIcon('arrow',14));b.onclick=func;atlasRelatedActions.append(b)}
atlasLinksPanel.insertAdjacentElement('afterend',atlasRightCoverage);atlasRightCoverage.insertAdjacentElement('afterend',atlasRelatedActions);atlasRelatedActions.insertAdjacentElement('afterend',atlasResearchTools);
function atlasLuminousRenderSidebar(){
 const edges=project.edges||[],nodes=project.nodes||[],sourced=edges.filter(e=>String(e.citation||'').trim()||String(e.url||'').trim());
 atlasNavCounts.entities.textContent=String(nodes.length);atlasNavCounts.relationships.textContent=String(edges.length);atlasNavCounts.evidence.textContent=String(sourced.length);
 const citations=new Set([...edges,...nodes].map(e=>String(e.url||e.citation||'').trim()).filter(Boolean));atlasNavCounts.sources.textContent=String(citations.size);
 const list=[...atlasCounts.children];list.sort((a,b)=>Number(b.lastChild?.textContent||0)-Number(a.lastChild?.textContent||0));
 for(const row of list){const value=Number(row.lastChild?.textContent||0);row.hidden=value===0;const label=row.firstChild?.textContent?.trim();if(!label)continue;
  row.title='Filter to '+label;row.setAttribute('role','button');row.setAttribute('tabindex','0');row.style.cursor='pointer';
  row.onclick=()=>{atlasTypeSelect.value=label;atlasTypeSelect.dispatchEvent(new Event('change',{bubbles:true}))};row.onkeydown=ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();row.click()}};
  atlasCounts.append(row)
 }
}
function atlasLuminousUpdateInspector(){
 const atlasRoot=$('details'), atlasChildren=[...atlasRoot.children], atlasActionsStart=atlasChildren.findIndex(v=>v.classList?.contains('actionrow'));
 const toolsInner=atlasResearchTools.querySelector('.atlas-research-tools-inner');toolsInner.replaceChildren();
 if(atlasActionsStart>=0)for(const el of atlasChildren.slice(atlasActionsStart))toolsInner.append(el);
 atlasResearchTools.hidden=atlasActionsStart<0;
 const n=selected?.kind==='node'?project.nodes.find(x=>x.id===selected.id):null;
 const e=selected?.kind==='edge'?project.edges.find(x=>x.id===selected.id):null;
 $('atlasHeroName').textContent=n?.label||e?.label||'Select an entity';
 $('atlasHeroType').textContent=n?.type|| (e?'Relationship · '+(e.confidence||'Unverified'):'Investigate the network');
 $('atlasHeroIcon').textContent=n?SYMBOL[n.type]:e?'↗':'◇';
 const subset=n?project.edges.filter(x=>x.source===n.id||x.target===n.id):e?[e]:project.edges;
 const sourced=subset.filter(x=>String(x.citation||'').trim()||String(x.url||'').trim()).length;
 const rate=subset.length?Math.round(sourced*100/subset.length):0;
 $('atlasRightPercent').textContent=subset.length?rate+'%':'—';
 $('atlasRightRing').style.setProperty('--coverage',rate+'%');
 $('atlasRightCoverageLabel').replaceChildren();
 const head=document.createTextNode(subset.length?`${sourced} of ${subset.length} relationships have supporting sources`:'No relationships to evaluate');
 const small=document.createElement('small');small.textContent='Coverage measures documentation, not correctness.';$('atlasRightCoverageLabel').append(head,small);
}
const atlasLuminousOldRender=renderUI;
renderUI=function(){atlasLuminousOldRender();atlasLuminousRenderSidebar();atlasLuminousUpdateInspector()};

function atlasDrawIcon(type,x,y){
 const usernameGlyph=()=>{ctx.font='bold 21px ui-monospace,Menlo,monospace';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText('@',0,0)};
 const person=()=>{ctx.beginPath();ctx.arc(0,-5,5.5,0,Math.PI*2);ctx.stroke();ctx.beginPath();ctx.moveTo(-11,10);ctx.quadraticCurveTo(-10,0,0,1);ctx.quadraticCurveTo(10,0,11,10);ctx.stroke()};
 const building=()=>{ctx.strokeRect(-8,-10,16,21);ctx.beginPath();ctx.moveTo(-12,11);ctx.lineTo(12,11);for(let a=-4;a<=4;a+=8){ctx.moveTo(a,-6);ctx.lineTo(a,-3);ctx.moveTo(a,1);ctx.lineTo(a,4)}ctx.moveTo(0,11);ctx.lineTo(0,7);ctx.stroke()};
 const globe=()=>{ctx.beginPath();ctx.arc(0,0,11,0,Math.PI*2);ctx.moveTo(-11,0);ctx.lineTo(11,0);ctx.moveTo(0,-11);ctx.bezierCurveTo(-8,-5,-8,5,0,11);ctx.bezierCurveTo(8,5,8,-5,0,-11);ctx.stroke()};
 const mail=()=>{ctx.strokeRect(-12,-8,24,16);ctx.beginPath();ctx.moveTo(-12,-8);ctx.lineTo(0,1);ctx.lineTo(12,-8);ctx.stroke()};
 const server=()=>{ctx.strokeRect(-10,-10,20,7);ctx.strokeRect(-10,2,20,7);for(const p of [-6,-2]){ctx.beginPath();ctx.arc(6,p,1,0,Math.PI*2);ctx.fill()}};
 const phone=()=>{ctx.beginPath();ctx.moveTo(-7,-10);ctx.lineTo(-10,-6);ctx.bezierCurveTo(-7,4,1,11,6,10);ctx.lineTo(10,6);ctx.lineTo(5,2);ctx.lineTo(2,5);ctx.bezierCurveTo(-1,3,-4,0,-5,-3);ctx.lineTo(-2,-6);ctx.closePath();ctx.stroke()};
 const doc=()=>{ctx.beginPath();ctx.moveTo(-8,-11);ctx.lineTo(5,-11);ctx.lineTo(9,-7);ctx.lineTo(9,11);ctx.lineTo(-8,11);ctx.closePath();ctx.stroke();ctx.beginPath();ctx.moveTo(-3,-3);ctx.lineTo(5,-3);ctx.moveTo(-3,2);ctx.lineTo(5,2);ctx.stroke()};
 const pin=()=>{ctx.beginPath();ctx.moveTo(0,12);ctx.bezierCurveTo(-14,-4,-9,-11,0,-11);ctx.bezierCurveTo(9,-11,14,-4,0,12);ctx.stroke();ctx.beginPath();ctx.arc(0,-3,3,0,Math.PI*2);ctx.stroke()};
 ctx.save();ctx.translate(x,y);ctx.scale(1.18,1.18);ctx.lineWidth=1.7;ctx.lineCap='round';ctx.lineJoin='round';
 (type==='Username'?usernameGlyph:type==='Person'?person:['Organization'].includes(type)?building:['Domain','Website'].includes(type)?globe:type==='Email'?mail:type==='Phone'?phone:type==='IP Address'?server:['Place'].includes(type)?pin:doc)();ctx.restore()
}
const atlasPriorDraw=draw;
draw=function(){
 if(!ctx)return;ctx.clearRect(0,0,stage.w,stage.h);
 ctx.save();ctx.translate(view.x,view.y);ctx.scale(view.scale,view.scale);
 const nodeMap=new Map(project.nodes.map(n=>[n.id,n]));
 // Draw connections underneath nodes, using analyst-selected confidence levels.
 for(const edge of project.edges){const a=nodeMap.get(edge.source),b=nodeMap.get(edge.target);if(!a||!b)continue;
  const chosen=selected?.kind==='edge'&&selected.id===edge.id;
  const isUnverified=edge.confidence==='Unverified';const col=edge.confidence==='Documented'?'#37bac9':edge.confidence==='Probable'?'#a387cc':'#758494';
  const dx=b.x-a.x,dy=b.y-a.y,dist=Math.hypot(dx,dy)||1,ux=dx/dist,uy=dy/dist;
  const sx=a.x+ux*34,sy=a.y-11+uy*25,ex=b.x-ux*34,ey=b.y-11-uy*25;
  ctx.save();ctx.lineWidth=chosen?2.2:1.15;ctx.strokeStyle=chosen?'#c4f8ff':col;ctx.shadowBlur=chosen?10:2;ctx.shadowColor=col;ctx.globalAlpha=chosen?1:.78;ctx.setLineDash(isUnverified?[6,6]:[]);ctx.beginPath();ctx.moveTo(sx,sy);ctx.lineTo(ex,ey);ctx.stroke();ctx.setLineDash([]);ctx.restore();
  if(chosen||(project.edges.length<90&&view.scale>=.78)){const mx=(a.x+b.x)/2,my=(a.y+b.y)/2-10;ctx.font='500 10px system-ui';const name=edge.label.length>22?edge.label.slice(0,21)+'…':edge.label;const tw=ctx.measureText(name).width+18;
  ctx.save();ctx.shadowColor=chosen?col:'#020507';ctx.shadowBlur=chosen?6:1;roundRect(mx-tw/2,my-12,tw,24,3);ctx.fillStyle=chosen?'#10232be8':'#0a1217f5';ctx.fill();ctx.shadowBlur=0;ctx.strokeStyle=chosen?'#80dce7':col+'8c';ctx.lineWidth=.8;ctx.stroke();ctx.fillStyle=chosen?'#f5fcff':'#b7c7d0';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(name,mx,my);ctx.restore();}
 }
 const atlasNodeDegree=new Map(project.nodes.map(n=>[n.id,0]));for(const e of project.edges){atlasNodeDegree.set(e.source,(atlasNodeDegree.get(e.source)||0)+1);atlasNodeDegree.set(e.target,(atlasNodeDegree.get(e.target)||0)+1)}
 for(const n of project.nodes){const selectedNode=selected?.kind==='node'&&selected.id===n.id;const color=atlasSmartColors[n.type]||'#a6b0c3';const degree=atlasNodeDegree.get(n.id)||0;const radius=26+Math.min(16,Math.log2(1+degree)*4)+(selectedNode?6:0);
  ctx.save();ctx.shadowColor=color;ctx.shadowBlur=selectedNode?23:5;ctx.fillStyle='#091219ee';ctx.beginPath();ctx.arc(n.x,n.y-12,radius,0,Math.PI*2);ctx.fill();ctx.lineWidth=selectedNode?2:1.2;ctx.strokeStyle=selectedNode?'#baf3f9':color;ctx.stroke();
  ctx.shadowBlur=0;ctx.beginPath();ctx.arc(n.x,n.y-12,radius-5,0,Math.PI*2);ctx.fillStyle=selectedNode?'#12343d99':'#0e1e2488';ctx.fill();ctx.globalAlpha=selectedNode?1:.9;ctx.strokeStyle=selectedNode?'#91dfeb':color;ctx.fillStyle=color;atlasDrawIcon(n.type,n.x,n.y-12);
  ctx.globalAlpha=1;let label=n.label;ctx.font=(selectedNode?'650 ':'550 ')+'13px system-ui';while(ctx.measureText(label).width>166&&label.length>1)label=label.slice(0,-1);if(label!==n.label)label+='…';const nameWidth=Math.max(87,Math.min(194,ctx.measureText(label).width+22));
  roundRect(n.x-nameWidth/2,n.y+18+(radius-26),nameWidth,27,3);ctx.fillStyle=selectedNode?'#12232af5':'#0b1217f5';ctx.shadowColor=selectedNode?color:'#000';ctx.shadowBlur=selectedNode?8:0;ctx.fill();ctx.shadowBlur=0;ctx.lineWidth=1;ctx.strokeStyle=selectedNode?color:'#344954';ctx.stroke();ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#e4edf2';ctx.fillText(label,n.x,n.y+33+(radius-26));
  const badge=n.type.toUpperCase();ctx.font='700 10px ui-monospace,monospace';const bw=ctx.measureText(badge).width+18;roundRect(n.x-bw/2,n.y+50+(radius-26),bw,16,3);ctx.fillStyle='#080e13';ctx.fill();ctx.strokeStyle=selectedNode?color:'#304750';ctx.lineWidth=.8;ctx.stroke();ctx.fillStyle=selectedNode?'#c5f6fa':'#97abb8';ctx.fillText(badge,n.x,n.y+58+(radius-26));ctx.restore();
 }
 ctx.restore();
 const label=selected?.kind==='node'?nodeMap.get(selected.id)?.label:selected?.kind==='edge'?project.edges.find(e=>e.id===selected.id)?.label:null;
 $('atlasHudStatus').textContent=`${label||'NETWORK'} · ${Math.round(view.scale*100)}% ZOOM`;atlasRenderMinimap();
};
nodeAt=function(p){const w=world(p);return [...project.nodes].reverse().find(n=>Math.abs(w.x-n.x)<=98&&w.y>=n.y-54&&w.y<=n.y+74)};

// Atlas v0.11 Operations: graph multi-selection and restricted Atlas commands.
// No arbitrary shell execution or arbitrary HTTP requests.
const opsSelected = new Set();
let opsMarquee = false, opsGesture = null;
const opsUndo = [], opsRedo = [];
const opsMaxUndo = 30;
function opsPruneSelection(){
 const present=new Set(project.nodes.map(n=>n.id));
 for(const id of [...opsSelected])if(!present.has(id))opsSelected.delete(id);
}
function opsSyncSelection(){
 opsPruneSelection();
 if(opsSelected.size===1&&!selected)select('node',opsSelected.values().next().value);
 atlasSyncDrawer();
 opsMarqueeButton.classList.toggle('active',opsMarquee);
 opsMarqueeButton.setAttribute('aria-pressed',String(opsMarquee));
 draw();
}
function opsSetSelection(ids, additive=false){
 if(!additive)opsSelected.clear();
 for(const id of ids)if(project.nodes.some(n=>n.id===id))opsSelected.add(id);
 if(opsSelected.size===1){const id=[...opsSelected][0];select('node',id)}
 opsSyncSelection();
}
function opsClearSelection(){
 opsSelected.clear();
 // Explicit Clear is the user's deliberate exit from the pinned focus view.
 atlasPerfPinnedFocus=null;
 if(selected)select(null,null);
 opsSyncSelection();
}
function opsSelectNeighbors(){
 if(selected?.kind!=='node'){toast('Select a node first');return}
 const ids=new Set([selected.id]);
 for(const edge of project.edges){if(edge.source===selected.id)ids.add(edge.target);if(edge.target===selected.id)ids.add(edge.source)}
 opsSetSelection([...ids]);
 toast(`${ids.size} connected entities selected`);
}
function opsSaveMove(before){
 if(!before||!before.size)return;
 const after=new Map([...before.keys()].map(id=>{const n=project.nodes.find(v=>v.id===id);return [id,n?{x:n.x,y:n.y}:null]}));
 if(![...before].some(([id,pos])=>{const n=after.get(id);return n&&(n.x!==pos.x||n.y!==pos.y)}))return;
 opsUndo.push({before,after});if(opsUndo.length>opsMaxUndo)opsUndo.shift();opsRedo.length=0;
 save();renderUI();draw();
}
function opsUndoMove(redo=false){
 const from=redo?opsRedo:opsUndo,to=redo?opsUndo:opsRedo;
 if(!from.length){toast('No group movement to '+(redo?'redo':'undo'));return}
 const step=from.pop(),coords=redo?step.after:step.before;
 for(const [id,p] of coords){const node=project.nodes.find(n=>n.id===id);if(node&&p){node.x=p.x;node.y=p.y}}
 to.push(step);save();renderUI();draw();toast(redo?'Group movement redone':'Group movement undone');
}
const opsControls=document.createElement('div');opsControls.className='atlas-group-controls';opsControls.setAttribute('aria-label','Graph group controls');
function opsControl(text,tip,cb){const b=document.createElement('button');b.type='button';b.textContent=text;b.title=tip;b.onclick=cb;opsControls.append(b);return b}
const opsMarqueeButton=opsControl('▧ Select area','Click, then drag a rectangle on the graph (G)',()=>{opsMarquee=!opsMarquee;opsSyncSelection()});
opsControl('Select all','Select all nodes',()=>opsSetSelection(project.nodes.map(n=>n.id)));
const atlasNeighborsButton=opsControl('Neighbors','Select the current entity and its neighbors',opsSelectNeighbors);
const atlasClearButton=opsControl('Clear','Clear selected nodes',opsClearSelection);
const opsCount=document.createElement('span');opsCount.className='atlas-group-count';opsCount.textContent='0 selected';opsControls.append(opsCount);
$('canvaswrap').append(opsControls);
const opsOldDraw=draw;
draw=function(){opsOldDraw();if(!ctx)return;
 if(opsSelected.size){ctx.save();ctx.translate(view.x,view.y);ctx.scale(view.scale,view.scale);
  for(const node of project.nodes)if(opsSelected.has(node.id)){
   ctx.strokeStyle='#70f1fc';ctx.lineWidth=1.6/view.scale;ctx.setLineDash([5/view.scale,4/view.scale]);
   ctx.beginPath();ctx.arc(node.x,node.y-12,42,0,2*Math.PI);ctx.stroke();
  }
  ctx.restore();}
 if(opsGesture?.kind==='marquee'){
  const a=opsGesture.start,b=opsGesture.last;
  ctx.save();ctx.strokeStyle='#5de9f5';ctx.fillStyle='#37dff017';ctx.lineWidth=1.5;ctx.setLineDash([6,4]);
  const left=Math.min(a.x,b.x),top=Math.min(a.y,b.y),w=Math.abs(a.x-b.x),h=Math.abs(a.y-b.y);
  ctx.fillRect(left,top,w,h);ctx.strokeRect(left,top,w,h);ctx.restore();}
};
// Capture selection gestures ahead of the original single-node drag handler.
canvas.addEventListener('pointerdown',ev=>{
 if(ev.button!==0)return;
 const p=point(ev),node=nodeAt(p);
 if(ev.shiftKey&&node){
  ev.preventDefault();ev.stopImmediatePropagation();
  if(opsSelected.has(node.id))opsSelected.delete(node.id);else opsSelected.add(node.id);
  opsSyncSelection();return;
 }
 if(opsMarquee||ev.shiftKey){
  ev.preventDefault();ev.stopImmediatePropagation();canvas.setPointerCapture(ev.pointerId);
  if(node&&opsSelected.has(node.id)&&opsSelected.size>1){
   opsGesture={kind:'group',start:p,last:p,before:new Map(project.nodes.filter(n=>opsSelected.has(n.id)).map(n=>[n.id,{x:n.x,y:n.y}]))};
  }else if(node){opsSetSelection([node.id]);opsGesture=null}
  else{opsGesture={kind:'marquee',start:p,last:p,additive:ev.shiftKey};if(!ev.shiftKey)opsSelected.clear();opsSyncSelection()}
  return;
 }
 if(node&&opsSelected.size>1&&opsSelected.has(node.id)){
  ev.preventDefault();ev.stopImmediatePropagation();canvas.setPointerCapture(ev.pointerId);
  opsGesture={kind:'group',start:p,last:p,before:new Map(project.nodes.filter(n=>opsSelected.has(n.id)).map(n=>[n.id,{x:n.x,y:n.y}]))};
  return;
 }
 // Clicking outside a multi-selection returns the graph to ordinary editing.
 if(opsSelected.size){opsSelected.clear();opsSyncSelection()}
},true);
canvas.addEventListener('pointermove',ev=>{
 if(!opsGesture)return;ev.preventDefault();ev.stopImmediatePropagation();
 const p=point(ev),dx=(p.x-opsGesture.last.x)/view.scale,dy=(p.y-opsGesture.last.y)/view.scale;
 if(opsGesture.kind==='group')for(const n of project.nodes)if(opsSelected.has(n.id)){
  n.x=Math.max(-49999,Math.min(49999,n.x+dx));n.y=Math.max(-49999,Math.min(49999,n.y+dy));
 }
 opsGesture.last=p;draw();
},true);
function opsEndGesture(ev){
 if(!opsGesture)return;
 ev.preventDefault();ev.stopImmediatePropagation();
 const g=opsGesture;opsGesture=null;
 if(g.kind==='group')opsSaveMove(g.before);
 if(g.kind==='marquee'){
  const loX=Math.min(g.start.x,g.last.x),hiX=Math.max(g.start.x,g.last.x);
  const loY=Math.min(g.start.y,g.last.y),hiY=Math.max(g.start.y,g.last.y);
  const ids=project.nodes.filter(n=>{const x=n.x*view.scale+view.x,y=(n.y-12)*view.scale+view.y;return x>=loX&&x<=hiX&&y>=loY&&y<=hiY}).map(n=>n.id);
  opsSetSelection(ids,true);
  // Panning or an empty marquee must never dismiss a pinned focus.
  if(!opsSelected.size&&!g.additive&&selected&&!atlasPerfSettings.focus)select(null,null);
  toast(`${opsSelected.size} nodes selected. Drag a selected node to move the group.`);
 }
 draw();
}
canvas.addEventListener('pointerup',opsEndGesture,true);
canvas.addEventListener('pointercancel',opsEndGesture,true);
const opsOriginalActivate=activateServerProject;
activateServerProject=async function(id,beforeApply){
 await opsOriginalActivate(id,async()=>{
  if(beforeApply)await beforeApply();
  if(id!==activeProjectId&&!atlasScenarioLeaveForCase())throw Error('Scenario has unsaved changes');
  opsSelected.clear();opsUndo.length=0;opsRedo.length=0;atlasPerfPinnedFocus=null;
 });
 opsSyncSelection();
};

// Native menu bar, made from real actions rather than decorative menu labels.
const opsMenubar=document.createElement('nav');opsMenubar.className='atlas-menu-bar';opsMenubar.setAttribute('aria-label','Application menu');
document.querySelector('.top').insertAdjacentElement('afterend',opsMenubar);
const opsMenuRefs=[];
function opsCloseMenus(restoreFocus=false){
 for(const {button,popup} of opsMenuRefs){
  if(!popup.hidden&&restoreFocus)button.focus();
  popup.hidden=true;button.setAttribute('aria-expanded','false');
 }
}
function opsMenu(name,items){
 const wrap=document.createElement('div');wrap.className='atlas-menu-wrapper';
 const button=document.createElement('button');button.type='button';button.className='atlas-menu-button';button.textContent=name;button.setAttribute('aria-haspopup','menu');button.setAttribute('aria-expanded','false');
 const popup=document.createElement('div');popup.className='atlas-menu-popup';popup.hidden=true;popup.setAttribute('role','menu');
 for(const item of items){if(item===null){const sep=document.createElement('div');sep.className='atlas-menu-separator';popup.append(sep);continue}
  const el=document.createElement('button');el.type='button';el.className='atlas-menu-item';el.setAttribute('role','menuitem');
  const text=document.createElement('span');text.textContent=item[0];const hint=document.createElement('small');hint.textContent=item[2]||'';el.append(text,hint);
  el.onclick=()=>{opsCloseMenus(true);item[1]()};popup.append(el);
 }
 button.onclick=()=>{const opening=popup.hidden;opsCloseMenus();popup.hidden=!opening;button.setAttribute('aria-expanded',String(opening));if(opening)popup.querySelector('button')?.focus()};
 popup.addEventListener('keydown',event=>{
  const items=[...popup.querySelectorAll('button:not([disabled])')].filter(item=>!item.hidden);
  const index=items.indexOf(document.activeElement);
  const next={ArrowDown:(index+1)%items.length,ArrowUp:(index+items.length-1)%items.length,Home:0,End:items.length-1};
  if(items.length&&Object.hasOwn(next,event.key)){event.preventDefault();items[next[event.key]].focus()}
 });
 wrap.addEventListener('focusout',event=>{if(event.relatedTarget&&!wrap.contains(event.relatedTarget)){popup.hidden=true;button.setAttribute('aria-expanded','false')}});
 wrap.append(button,popup);opsMenubar.append(wrap);
 const menu={button,popup,wrap};opsMenuRefs.push(menu);return menu;
}
document.addEventListener('pointerdown',ev=>{if(!opsMenubar.contains(ev.target)&&!ev.target.closest('.atlas-graph-display-trigger'))opsCloseMenus()},true);
function opsRunSelectedTransform(provider){
 const n=selected?.kind==='node'?project.nodes.find(x=>x.id===selected.id):null;
 if(!n){toast('Select a graph entity first');return}
 if(provider==='wikidata'&&['Person','Organization','Place','Event'].includes(n.type))void runWikidata(n);
 else if(provider==='rdap'&&n.type==='Domain')void runRegistration(n,'rdap');
 else if(provider==='ct'&&n.type==='Domain')void runRegistration(n,'ct');
 else if(provider==='dns'&&n.type==='Domain')void resolveDns(n,document.createElement('button'));
 else toast(`${provider.toUpperCase()} is not available for ${n.type}`);
}
const opsShortcuts=document.createElement('div');opsShortcuts.className='atlas-shortcut-modal';opsShortcuts.hidden=true;
opsShortcuts.innerHTML='<div class="atlas-shortcut-card" role="dialog" aria-modal="true" aria-labelledby="opsHelpTitle"><h2 id="opsHelpTitle">Atlas · Keyboard shortcuts</h2><p><strong>Ctrl/⌘ + `</strong> — Toggle command console<br><strong>Ctrl/⌘ + K</strong> — Command palette<br><strong>G</strong> — Toggle rectangle selection<br><strong>Shift + Click</strong> — Add or remove a graph node<br><strong>Shift + Drag</strong> — Select a rectangular region<br><strong>Drag selected node</strong> — Move the selected group<br><strong>Escape</strong> — Close menus or console<br><strong>↑ / ↓</strong> — Command history (console input)</p><button type="button" class="button primary">Close</button></div>';
document.body.append(opsShortcuts);
opsShortcuts.querySelector('button').onclick=()=>opsShortcuts.hidden=true;
opsShortcuts.addEventListener('pointerdown',ev=>{if(ev.target===opsShortcuts)opsShortcuts.hidden=true});
function opsRearrange(kind){const o=[...atlasLayout.options].find(x=>x.value===kind);if(o){atlasLayout.value=kind;atlasLayout.dispatchEvent(new Event('change'))}}
function opsMenuInit(){
 opsMenu('Investigation',[
  ['New investigation',()=>void newServerProject(false),''],
  ['Save changes',()=>void settleWrites().then(()=>toast('Saved')).catch(e=>toast(e.message)),''],null,
  ['Import JSON',()=>$('importButton').click(),''],['Export JSON',()=>$('exportJson').click(),'']
 ]);
 opsMenu('Edit',[
  ['Add entity',()=>$('addEntity').click(),''],['Add relationship',()=>$('addEdge').click(),''],null,
  ['Select all nodes',()=>opsSetSelection(project.nodes.map(n=>n.id)),''],['Select neighbors',opsSelectNeighbors,''],['Clear selection',opsClearSelection,''],null,
  ['Undo group move',()=>opsUndoMove(false),''],['Redo group move',()=>opsUndoMove(true),'']
 ]);
 opsMenu('Graph',[
  ['Rectangle selection',()=>{opsMarquee=!opsMarquee;opsSyncSelection()},'G'],['Fit entire graph',fit,'F'],null,
  ['Radial layout',()=>opsRearrange('radial'),''],['Grid layout',()=>opsRearrange('grid'),''],['Hierarchy layout',()=>opsRearrange('hierarchy'),'']
 ]);
 opsMenu('Research',[
  ['Evidence review',()=>evidenceButton.click(),''],['AI assistant',()=>aiButton.click(),''],null,
  ['DNS for selected domain',()=>opsRunSelectedTransform('dns'),''],['RDAP for selected domain',()=>opsRunSelectedTransform('rdap'),''],['Certificate transparency',()=>opsRunSelectedTransform('ct'),''],['Wikidata research',()=>opsRunSelectedTransform('wikidata'),''],null,
  ['Open SpiderFoot portal ↗',()=>window.open('http://127.0.0.1:5001/','_blank','noopener,noreferrer'),'']
 ]);
 opsMenu('Tools',[
  ['Command center · Dock',()=>opsOpenConsole('dock'),'⌘`'],['Command center · Floating',()=>opsOpenConsole('float'),''],['Command center · Expanded',()=>opsOpenConsole('max'),''],
  ['Command palette',atlasOpenCommands,'⌘K'],['Close command center',opsCloseConsole,'Esc'],null,['API documentation',()=>window.open('/docs','_blank','noopener,noreferrer'),'']
 ]);
 opsMenu('Display',[
  ['Adaptive detail',()=>{atlasPerfMode.value='auto';atlasPerfMode.onchange();toast('Adaptive detail enabled')},''],
  ['Detailed rendering',()=>{atlasPerfMode.value='detail';atlasPerfMode.onchange();toast('Detailed rendering enabled')},''],
  ['Overview rendering',()=>{atlasPerfMode.value='performance';atlasPerfMode.onchange();toast('Overview rendering enabled')},''],
  ['Focus selection',()=>{atlasPerfFocusCheck.click();toast(atlasPerfFocusCheck.checked?'Focus selection on':'Focus selection off')},''],
  ['Toggle minimap',()=>{atlasOverview.hidden=!atlasOverview.hidden;draw();toast(atlasOverview.hidden?'Minimap hidden':'Minimap shown')},''],
  ['Investigation summary',()=>atlasToggleSummary(atlasSummary.hidden),''],
  ['Toggle graph halos',()=>atlasToggleGraphHalos(),'']
 ]);
 opsMenu('Help',[['Keyboard shortcuts',()=>{opsShortcuts.hidden=false},''],['Console help',()=>{opsOpenConsole('float');void opsExecute('help')},''],['About Atlas',()=>toast('Atlas Research · Operations Console · v0.11'),'']]);
 const status=document.createElement('span');status.className='atlas-menu-caption';status.textContent='ATLAS / OPERATIONS  ·  LOCAL';opsMenubar.append(status);
}

// Terminal-like command center: every command is allowlisted and mapped to Atlas actions.
const opsConsole=document.createElement('section');opsConsole.className='atlas-console mode-dock';opsConsole.hidden=true;opsConsole.setAttribute('aria-label','Atlas command center');
opsConsole.innerHTML=`<div class="atlas-console-titlebar" id="opsConsoleDrag"><span class="atlas-console-led"></span><span class="atlas-console-title">ATLAS // COMMAND CENTER</span><span class="spacer"></span><button type="button" class="atlas-console-icon" data-mode="dock" title="Dock command center">Dock</button><button type="button" class="atlas-console-icon" data-mode="float" title="Floating window">Float</button><button type="button" class="atlas-console-icon" data-mode="max" title="Expand window">Expand</button><button type="button" class="atlas-console-icon" data-mode="close" title="Close window">✕</button></div><div class="atlas-console-tabs" id="opsTabs" role="tablist"></div><div class="atlas-console-output" id="opsOutput" role="log" aria-live="polite"></div><form class="atlas-console-input-row" id="opsForm"><label for="opsInput">atlas &gt;</label><input id="opsInput" class="atlas-console-input" type="text" autocapitalize="off" autocomplete="off" spellcheck="false" placeholder="Type help to list commands" aria-label="Atlas command" maxlength="300"/><button type="submit" class="atlas-console-icon">Run ↵</button></form><div class="atlas-console-footer"><span>ATLAS COMMANDS ONLY · NO OS SHELL</span><span>↑↓ history · Tab complete</span></div>`;
document.body.append(opsConsole);
const opsOutput=$('opsOutput'),opsInput=$('opsInput'),opsTabs=$('opsTabs');
const opsSessions=[];let opsCurrentSession=0;let opsSessionId=0;
function opsNewSession(){const s={id:++opsSessionId,title:`Terminal ${opsSessionId}`,lines:[{text:'Atlas command console. Type help for available commands.',kind:'muted'}],history:[],index:0};opsSessions.push(s);opsCurrentSession=s.id;opsRenderTabs();opsRenderOutput();return s}
function opsSession(){return opsSessions.find(s=>s.id===opsCurrentSession)||opsSessions[0]}
function opsRenderTabs(){opsTabs.replaceChildren();for(const s of opsSessions){const b=document.createElement('button');b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(s.id===opsCurrentSession));b.className='atlas-console-tab'+(s.id===opsCurrentSession?' active':'');b.textContent=s.title;b.onclick=()=>{opsCurrentSession=s.id;opsRenderTabs();opsRenderOutput();opsInput.focus()};opsTabs.append(b)}const plus=document.createElement('button');plus.type='button';plus.className='atlas-console-tab atlas-console-new-tab';plus.textContent='＋';plus.title='New command tab';plus.onclick=()=>{opsNewSession();opsInput.focus()};opsTabs.append(plus)}
function opsRenderOutput(){opsOutput.replaceChildren();for(const item of opsSession().lines){const div=document.createElement('div');div.className='atlas-console-line '+(item.kind||'');div.textContent=item.text;opsOutput.append(div)}opsOutput.scrollTop=opsOutput.scrollHeight}
function opsPrint(message,kind=''){const session=opsSession();session.lines.push({text:String(message),kind});if(session.lines.length>450)session.lines.splice(0,session.lines.length-450);opsRenderOutput()}
function opsConsoleMode(mode){opsConsole.classList.remove('mode-dock','mode-float','mode-max');opsConsole.style.removeProperty('left');opsConsole.style.removeProperty('top');opsConsole.style.removeProperty('right');opsConsole.classList.add('mode-'+mode);for(const b of opsConsole.querySelectorAll('[data-mode]'))b.classList.toggle('active',b.dataset.mode===mode)}
function opsOpenConsole(mode='dock'){opsConsoleMode(mode);opsConsole.hidden=false;opsInput.focus()}
function opsCloseConsole(){opsConsole.hidden=true}
for(const button of opsConsole.querySelectorAll('[data-mode]'))button.onclick=()=>button.dataset.mode==='close'?opsCloseConsole():opsConsoleMode(button.dataset.mode);
let opsWindowDrag=null;
$('opsConsoleDrag').addEventListener('pointerdown',ev=>{
 if(!opsConsole.classList.contains('mode-float')||ev.target.closest('button'))return;
 opsWindowDrag={x:ev.clientX,y:ev.clientY,left:opsConsole.getBoundingClientRect().left,top:opsConsole.getBoundingClientRect().top};
 $('opsConsoleDrag').setPointerCapture(ev.pointerId);
});
$('opsConsoleDrag').addEventListener('pointermove',ev=>{
 if(!opsWindowDrag)return;
 opsConsole.style.left=Math.max(6,Math.min(window.innerWidth-opsConsole.offsetWidth-6,opsWindowDrag.left+ev.clientX-opsWindowDrag.x))+'px';
 opsConsole.style.top=Math.max(6,Math.min(window.innerHeight-opsConsole.offsetHeight-6,opsWindowDrag.top+ev.clientY-opsWindowDrag.y))+'px';
});
$('opsConsoleDrag').addEventListener('pointerup',()=>opsWindowDrag=null);
$('opsConsoleDrag').addEventListener('pointercancel',()=>opsWindowDrag=null);
function opsTokens(input){const result=[],pattern=/"(?:\\.|[^"\\])*"|'[^']*'|\S+/g;for(const t of input.match(pattern)||[]){if(t.startsWith('"')&&t.endsWith('"'))result.push(t.slice(1,-1).replace(/\\"/g,'"'));else if(t.startsWith("'")&&t.endsWith("'"))result.push(t.slice(1,-1));else result.push(t)}return result}
const opsCompletions=['help','status','clear','project list','project open','project new','project save','entity list','entity focus','graph select all','graph select type','graph select neighbors','graph select clear','graph select area','graph move','graph fit','graph layout radial','graph layout grid','graph layout hierarchy','graph undo','graph redo','evidence review','ai open','transform dns','transform rdap','transform ct','transform wikidata','export json','console dock','console float','console max','console hide'];
async function opsExecute(raw){
 const text=String(raw||'').trim();if(!text)return;
 opsPrint('atlas > '+text,'prompt');const args=opsTokens(text);const a=(args[0]||'').toLowerCase(),b=(args[1]||'').toLowerCase();const rest=args.slice(2).join(' ');
 try{
 if(a==='help'||a==='?')return opsPrint('COMMANDS\n  status                       Project and graph status\n  project list | open <id/name> | new | save\n  entity list [search] | focus <id/name>\n  graph select all | type <type> | neighbors | clear | area\n  graph move <dx> <dy>         Shift selected nodes in graph units\n  graph undo | redo | fit | layout <radial|grid|hierarchy>\n  evidence review               Open source audit\n  ai open                       Open the AI assistant\n  transform <dns|rdap|ct|wikidata>   On selected entity\n  export json                   Download project JSON\n  console dock | float | max | hide\n  clear                         Clear this console tab\n\nCommands are Atlas operations, not Bash/Zsh.');
 if(a==='clear'){opsSession().lines=[];opsRenderOutput();return}
 if(a==='status')return opsPrint(`${project.title}\nProject: ${activeProjectId||'loading'} · revision ${serverVersion||'—'}\nNodes: ${project.nodes.length} · Links: ${project.edges.length} · Selected: ${opsSelected.size}\nBackend: ${serverReady?'connected':'not ready'}`,'success');
 if(a==='project'){
  if(b==='list'){const list=await api('/api/projects');return opsPrint(list.map(x=>`${x.id}  ${x.title}  (v${x.version})`).join('\n')||'No projects')}
  if(b==='open'){if(!rest)return opsPrint('Usage: project open <id or full title>','error');const list=await api('/api/projects');const matches=list.filter(p=>p.id===rest||p.title.toLowerCase()===rest.toLowerCase());if(matches.length!==1)return opsPrint(matches.length?'Multiple projects match':'Project not found','error');await switchAtlasCase(matches[0].id);return opsPrint(`Opened ${matches[0].title}`,'success')}
  if(b==='new'){await newServerProject(false);return opsPrint('New investigation request completed')}
  if(b==='save'){await settleWrites();return opsPrint('All pending changes saved','success')}
 }
 if(a==='entity'){
  if(b==='list'){const q=args.slice(2).join(' ').toLowerCase();const found=project.nodes.filter(n=>(n.label+' '+n.type).toLowerCase().includes(q));return opsPrint(found.slice(0,35).map(n=>`${n.id}  [${n.type}]  ${n.label}`).join('\n')+(found.length>35?`\n… ${found.length-35} more`:'' )||'No matches')}
  if(b==='focus'){if(!rest)return opsPrint('Usage: entity focus <id/name>','error');const match=project.nodes.filter(n=>n.id===rest||n.label.toLowerCase()===rest.toLowerCase());if(match.length!==1)return opsPrint(match.length?'Ambiguous entity name':'Entity not found','error');select('node',match[0].id);atlasFocusNode(match[0]);return opsPrint(`Focused: ${match[0].label}`,'success')}
 }
 if(a==='graph'){
  if(b==='fit'){fit();return opsPrint('Graph fitted')}
  if(b==='select'){
   const choice=(args[2]||'').toLowerCase();
   if(choice==='all')opsSetSelection(project.nodes.map(n=>n.id));
   else if(choice==='clear')opsClearSelection();
   else if(choice==='neighbors')opsSelectNeighbors();
   else if(choice==='area'){opsMarquee=true;opsSyncSelection();return opsPrint('Area selection enabled. Drag across the graph.')}
   else if(choice==='type'){const type=args.slice(3).join(' ');const matches=project.nodes.filter(n=>n.type.toLowerCase()===type.toLowerCase());if(!type)return opsPrint('Usage: graph select type <type>','error');opsSetSelection(matches.map(n=>n.id))}
   else return opsPrint('Usage: graph select all|type <type>|neighbors|clear|area','error');
   return opsPrint(`${opsSelected.size} nodes selected`,'success')
  }
  if(b==='move'){
   const dx=Number(args[2]),dy=Number(args[3]);if(args.length!==4||!Number.isFinite(dx)||!Number.isFinite(dy)||Math.abs(dx)>500||Math.abs(dy)>500)return opsPrint('Usage: graph move <dx> <dy> (maximum ±500)','error');
   if(!opsSelected.size)return opsPrint('Select nodes first, for example: graph select type Domain','error');
   const before=new Map(project.nodes.filter(n=>opsSelected.has(n.id)).map(n=>[n.id,{x:n.x,y:n.y}]));
   for(const n of project.nodes)if(opsSelected.has(n.id)){n.x=Math.max(-49999,Math.min(49999,n.x+dx));n.y=Math.max(-49999,Math.min(49999,n.y+dy))}
   opsSaveMove(before);return opsPrint(`Moved ${opsSelected.size} nodes by (${dx}, ${dy})`,'success')
  }
  if(b==='undo'){opsUndoMove();return opsPrint('Undid last group move')}
  if(b==='redo'){opsUndoMove(true);return opsPrint('Redid last group move')}
  if(b==='layout'&&['radial','grid','hierarchy'].includes(args[2])){opsRearrange(args[2]);return opsPrint('Layout requested')}
 }
 if(a==='evidence'&&b==='review'){evidenceButton.click();return opsPrint('Evidence review opened')}
 if(a==='ai'&&b==='open'){aiButton.click();return opsPrint('AI assistant opened')}
 if(a==='transform'&&['dns','rdap','ct','wikidata'].includes(b)){opsRunSelectedTransform(b);return opsPrint(`Requested ${b} transform on selected entity`)}
 if(a==='export'&&b==='json'){$('exportJson').click();return opsPrint('Project JSON exported')}
 if(a==='console'&&['dock','float','max','hide'].includes(b)){b==='hide'?opsCloseConsole():opsConsoleMode(b);return opsPrint('Console: '+b)}
 return opsPrint('Unknown or unsupported command. Type help for available Atlas commands.','error');
 }catch(error){opsPrint(error?.message||'Command failed','error')}
}
$('opsForm').addEventListener('submit',ev=>{ev.preventDefault();const value=opsInput.value.trim();if(!value)return;const s=opsSession();s.history.push(value);s.index=s.history.length;opsInput.value='';void opsExecute(value)});
opsInput.addEventListener('keydown',ev=>{
 const s=opsSession();if(ev.key==='ArrowUp'){ev.preventDefault();s.index=Math.max(0,s.index-1);opsInput.value=s.history[s.index]||''}
 else if(ev.key==='ArrowDown'){ev.preventDefault();s.index=Math.min(s.history.length,s.index+1);opsInput.value=s.history[s.index]||''}
 else if(ev.key==='Tab'){const input=opsInput.value.toLowerCase();const found=opsCompletions.filter(v=>v.startsWith(input));if(found.length===1){ev.preventDefault();opsInput.value=found[0]}}
});
document.addEventListener('keydown',ev=>{
 if(ev.target?.closest?.('.atlas-case-chooser, .atlas-scenario-workspace'))return;
 if((ev.ctrlKey||ev.metaKey)&&ev.key==='`'){ev.preventDefault();ev.stopImmediatePropagation();opsConsole.hidden?opsOpenConsole('dock'):opsCloseConsole();return}
 if(ev.key==='Escape'){
  if(ev.target?.closest?.('dialog, .modalback, [role=dialog]'))return;
  if(!opsShortcuts.hidden){ev.preventDefault();ev.stopImmediatePropagation();opsShortcuts.hidden=true;return}
  if(!opsConsole.hidden){ev.preventDefault();ev.stopImmediatePropagation();opsCloseConsole();return}
  if(opsMenuRefs.some(x=>!x.popup.hidden)){ev.preventDefault();ev.stopImmediatePropagation();opsCloseMenus(true);return}
  if(!atlasSummary.hidden&&atlasWorkspace.contains(ev.target)){ev.preventDefault();ev.stopImmediatePropagation();atlasToggleSummary(false);return}
  if(!atlasInspector.hidden&&atlasWorkspace.contains(ev.target)){ev.preventDefault();ev.stopImmediatePropagation();atlasCloseDrawer();return}
  if(opsSelected.size){ev.preventDefault();ev.stopImmediatePropagation();opsClearSelection();return}
 }
 const target=ev.target;if(target?.matches?.('input, textarea, select, [contenteditable]')||ev.ctrlKey||ev.metaKey||ev.altKey)return;
 if(ev.key.toLowerCase()==='g'&&!ev.shiftKey){ev.preventDefault();opsMarquee=!opsMarquee;opsSyncSelection()}
},true);
opsNewSession();opsMenuInit();
// Keep the application chrome synchronized with this generated release.
const opsBrandCaption=document.querySelector('.brandsub');
if(opsBrandCaption)opsBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · __ATLAS_VERSION__';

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

// Atlas v0.15 Graph Intelligence: structural graph research, never auto-imported.
const intelBackdrop=document.createElement('div');
intelBackdrop.className='atlas-intel-backdrop';intelBackdrop.hidden=true;
intelBackdrop.innerHTML=`<section class="atlas-intel-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasIntelTitle">
 <header class="atlas-intel-top"><div><div class="atlas-intel-eyebrow">ATLAS / GRAPH INTELLIGENCE</div><h2 id="atlasIntelTitle">Network analysis</h2><p>Explore graph structure and trace each observation to its evidence.</p></div><button type="button" class="atlas-intel-close" id="atlasIntelClose" aria-label="Close graph intelligence">×</button></header>
 <nav class="atlas-intel-tabs" id="atlasIntelTabs" aria-label="Analysis views"></nav>
 <div class="atlas-intel-content" id="atlasIntelContent"></div>
 <footer class="atlas-intel-foot"><span id="atlasIntelStatus">Read-only · no graph modifications</span><span>Structural overlap ≠ attribution</span></footer>
</section>`;
document.body.append(intelBackdrop);
const intelContent=$('atlasIntelContent'),intelTabs=$('atlasIntelTabs');
let intelOverview=null,intelProject=null,intelTab='overview',intelLastFocus=null;
const intelViews=[['overview','Overview'],['paths','Shortest path'],['shared','Shared neighbors'],['clusters','Clusters'],['candidates','Research leads'],['resolve','Resolve entities']];
function intelEl(tag,cls='',content=''){
 const e=document.createElement(tag);if(cls)e.className=cls;if(content!==undefined)e.textContent=String(content);return e;
}
function intelButton(label,handler,cls=''){
 const b=intelEl('button','atlas-intel-button '+cls,label);b.type='button';b.onclick=handler;return b;
}
function intelRow(title,sub=''){
 const r=intelEl('div','atlas-intel-row'),body=intelEl('div');body.append(intelEl('strong','',title));
 if(sub)body.append(intelEl('p','',sub));r.append(body);return {row:r,body};
}
function intelNote(text){intelContent.append(intelEl('p','atlas-intel-note',text))}
function intelSection(title){intelContent.append(intelEl('h3','atlas-intel-section',title))}
function intelEmpty(text){intelContent.append(intelEl('div','atlas-intel-empty',text))}
function intelClose(){intelBackdrop.hidden=true}
$('atlasIntelClose').onclick=intelClose;
intelBackdrop.addEventListener('pointerdown',ev=>{if(ev.target===intelBackdrop)intelClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!intelBackdrop.hidden){intelClose();ev.stopImmediatePropagation()}},true);
function intelHighlight(ids){
 opsSetSelection(ids);
 if(ids.length===1){const n=project.nodes.find(x=>x.id===ids[0]);if(n)atlasFocusNode(n)}
 intelClose();toast(`${ids.length} graph entities highlighted. Clear selection when finished.`);
}
function intelSelectionOptions(select,selectedId){
 select.replaceChildren();
 for(const node of [...project.nodes].sort((a,b)=>a.label.localeCompare(b.label)||a.id.localeCompare(b.id))){
  const op=document.createElement('option');op.value=node.id;op.textContent=`${node.label} · ${node.type}`;select.append(op);
 }
 if(selectedId&&project.nodes.some(n=>n.id===selectedId))select.value=selectedId;
}
function intelControlSelect(label,id,defaultId){
 const div=intelEl('div','atlas-intel-field'),lb=intelEl('label','',label),sel=document.createElement('select');sel.id=id;lb.htmlFor=id;
 intelSelectionOptions(sel,defaultId);div.append(lb,sel);return {div,sel};
}
function intelMetric(count,label){const box=intelEl('div','atlas-intel-metric');box.append(intelEl('strong','',count),intelEl('span','',label));return box}
function intelEvidenceDetails(via){
 const d=intelEl('details','atlas-intel-evidence'),s=intelEl('summary','','Inspect supporting graph records'),ul=intelEl('ul');d.append(s);
 for(const item of via){
  const li=intelEl('li');li.append(intelEl('strong','',`${item.entity.label}: `));
  const pairs=item.edges||item.evidence||[];
  for(const edge of pairs){
   const part=intelEl('div','',`${edge.id} · ${edge.label} · ${edge.confidence} · ${edge.provider||'analyst'} · ${edge.observedAt||'undated'}`);
   li.append(part);
   if(edge.citation)li.append(intelEl('div','','Citation: '+edge.citation));
   if(edge.url){
    try{const u=new URL(edge.url);if(u.protocol==='https:'||u.protocol==='http:'){
     const a=intelEl('a','',edge.url);a.href=edge.url;a.target='_blank';a.rel='noopener noreferrer';li.append(a);
    }}catch{}
   }
  }ul.append(li);
 }
 d.append(ul);return d;
}
function intelRenderOverview(){
 if(!intelOverview)return intelEmpty('No graph data has been loaded.');
 const s=intelOverview.summary,g=intelEl('div','atlas-intel-grid');
 for(const [num,label] of [[s.entities,'Entities'],[s.relationships,'Relationships'],[s.connectedComponents,'Connected components'],[s.structuralClusters,'Structural clusters']])g.append(intelMetric(num,label));
 intelContent.append(g);
 intelNote('These findings describe network topology. A highly connected entity or shared IP is not evidence of common identity, ownership or wrongdoing.');
 intelSection('Most connected entities');const list=intelEl('div','atlas-intel-list');
 for(const top of intelOverview.topConnected.slice(0,10)){
  const {row}=intelRow(`${top.entity.label} · ${top.entity.type}`,`${top.distinctNeighbors} distinct neighbor(s)`);
  row.append(intelButton('Locate',()=>intelHighlight([top.entity.id])));list.append(row);
 }
 if(!list.childElementCount)intelEmpty('Add entities and documented relationships to begin analysis.');else intelContent.append(list);
 if(intelOverview.truncated)intelNote('Analysis was bounded to avoid misleading high-volume pair generation. Some results were omitted.');
}
function intelRenderClusters(){
 intelNote('Connected components are fully disconnected subnetworks. Structural clusters use deterministic label propagation; they are visualization groups, not verified communities or identities.');
 for(const [kind,title] of [['components','Connected components'],['clusters','Structural clusters']]){
  intelSection(title);const list=intelEl('div','atlas-intel-list');
  for(const comp of (intelOverview?.[kind]||[]).slice(0,20)){
   const names=comp.preview.map(x=>x.label).join(' · ');const {row}=intelRow(`${comp.id} · ${comp.size} entities`,names);
   row.append(intelButton('Highlight',()=>intelHighlight(comp.nodeIds)));list.append(row);
  }if(list.childElementCount)intelContent.append(list);else intelEmpty('No groups to display.');
 }
}
function intelRenderCandidates(){
 intelNote('Candidate findings are research prompts based on shared graph neighbors. They are not proposed ownership or identity assertions, and Atlas will not insert new relationships automatically.');
 const list=intelEl('div','atlas-intel-list');
 for(const candidate of intelOverview?.candidates||[]){
  const {row,body}=intelRow(`${candidate.left.label} ↔ ${candidate.right.label}`,
    `${candidate.sharedCount} shared neighbor(s) · ${candidate.fullySourcedPaths} source-backed path(s) · ${candidate.documentedPaths} documented path(s)`);
  body.append(intelEvidenceDetails(candidate.via));
  row.append(intelButton('Highlight',()=>intelHighlight([candidate.left.id,candidate.right.id,...candidate.via.map(x=>x.entity.id)])));
  list.append(row);
 }
 if(!list.childElementCount)intelEmpty('No additional two-hop overlaps found in this investigation.');else intelContent.append(list);
}
let intelPathsRequest=0;
async function intelRunPath(){
 const one=$('intelPathFrom'),two=$('intelPathTo'),documented=$('intelDocumented');
 const sourced=$('intelSourced'),direction=$('intelPathDirection'),count=$('intelPathCount');
 const hops=$('intelPathMaxHops'),avoid=$('intelPathAvoid'),out=$('intelPathResults');
 if(!one?.value||!two?.value||!out)return;
 const requestNumber=++intelPathsRequest;
 const projectId=activeProjectId;
 out.replaceChildren(intelEl('p','','Finding evidence-backed alternative routes…'));
 try{
  const result=await api(`/api/projects/${encodeURIComponent(projectId)}/graph-intelligence/paths/explore`,{
   method:'POST',body:JSON.stringify({sourceId:one.value,targetId:two.value,
    evidence:documented.checked?'documented':sourced.checked?'sourced':'all',
    direction:direction.value,maxHops:Number(hops.value),maxPaths:Number(count.value),
    excludeNodeIds:avoid.value?[avoid.value]:[]})});
  if(requestNumber!==intelPathsRequest||!out.isConnected||intelBackdrop.hidden||activeProjectId!==projectId)return;
  out.replaceChildren();
  if(result.projectVersion!==intelOverview?.version){
   out.append(intelEl('div','atlas-intel-empty','This investigation changed. Close and reopen Network analysis to refresh the graph.'));return;
  }
  if(!result.found){out.append(intelEl('div','atlas-intel-empty',result.notice));return}
  const summary=intelEl('div','atlas-intel-path-summary',`${result.paths.length} distinct route(s) · ${result.filters.evidence} evidence · ${result.filters.direction} exploration`);
  out.append(summary);
  for(const path of result.paths){
   const prefix=path.rank===1?`${path.hops} hop(s): `:`Alternative ${path.rank} · ${path.hops} hop(s) · `;
   const {row,body}=intelRow(prefix+path.nodes.map(n=>n.label).join(' → '),
    `${path.documentedSteps}/${path.hops} documented · ${path.sourcedSteps}/${path.hops} source-backed link(s)`);
   row.classList.add('atlas-intel-path-result');
   body.append(intelEvidenceDetails(path.steps.map((e,i)=>({entity:path.nodes[i+1],edges:[e]}))));
   row.append(intelButton('Highlight path',()=>intelHighlight(path.nodes.map(n=>n.id)),'atlas-intel-primary'));
   out.append(row);
  }
  if(result.truncated)out.append(intelEl('p','atlas-intel-limit',result.notice));
  else if(result.maxPathsReached)out.append(intelEl('p','atlas-intel-path-hint','Showing up to the selected route limit. Additional routes may exist.'));
  out.append(intelEl('p','atlas-intel-path-hint','Path traversal is analytical only; the original direction, confidence and source records are retained. A connection is not attribution.'));
 }catch(err){
  if(requestNumber===intelPathsRequest&&out.isConnected)out.replaceChildren(intelEl('div','atlas-intel-empty',err.message||'Path request failed'));
 }
}
function intelRenderPath(){
 intelNote('Explore multiple distinct, loop-free paths. Paths are ranked by fewest hops, then by documented and source-backed relationships. The analysis is read-only.');
 const controls=intelEl('div','atlas-intel-controls');
 const sel=selected?.kind==='node'?selected.id:null;
 const a=intelControlSelect('From entity','intelPathFrom',sel||project.nodes[0]?.id);
 const b=intelControlSelect('To entity','intelPathTo',project.nodes.find(n=>n.id!==a.sel.value)?.id);
 const evidenceOptions=intelEl('div','atlas-intel-control-group');
 const sourced=intelEl('label','atlas-intel-toggle'),sc=document.createElement('input');sc.type='checkbox';sc.id='intelSourced';
 sourced.append(sc,document.createTextNode('Source-backed only'));
 const documented=intelEl('label','atlas-intel-toggle'),dc=document.createElement('input');dc.type='checkbox';dc.id='intelDocumented';
 documented.append(dc,document.createTextNode('Source-backed documented only'));
 dc.onchange=()=>{if(dc.checked)sc.checked=false};sc.onchange=()=>{if(sc.checked)dc.checked=false};
 evidenceOptions.append(sourced,documented);
 const opts=(label,id,choices,selectedValue)=>{
  const field=intelEl('div','atlas-intel-field'),lb=intelEl('label','',label),s=document.createElement('select');
  s.id=id;lb.htmlFor=id;
  for(const [value,title] of choices){const op=document.createElement('option');op.value=value;op.textContent=title;s.append(op)}
  s.value=selectedValue;field.append(lb,s);return field;
 };
 const direction=opts('Traversal direction','intelPathDirection',[
  ['undirected','Either direction (explore)'],['forward','Stored direction only']],'undirected');
 const count=opts('Routes to show','intelPathCount',[['1','1'],['2','2'],['3','3'],['5','5']],'3');
 const hops=opts('Maximum hops','intelPathMaxHops',[
  ['2','2'],['3','3'],['4','4'],['6','6'],['8','8'],['12','12']],'12');
 const avoid=opts('Avoid intermediary','intelPathAvoid',[
  ['','No exclusions'],...[...project.nodes].sort((x,y)=>x.label.localeCompare(y.label)||x.id.localeCompare(y.id))
   .map(n=>[n.id,`${n.label} · ${n.type}`])],'');
 controls.append(a.div,b.div,direction,count,hops,avoid,evidenceOptions,
  intelButton('Find paths',()=>void intelRunPath(),'atlas-intel-primary'));
 intelContent.append(controls);
 const out=intelEl('div','atlas-intel-list');out.id='intelPathResults';intelContent.append(out);
 if(project.nodes.length>=2)void intelRunPath();else intelEmpty('Add at least two entities to find paths.');
}
async function intelRunShared(){
 const sel=$('intelSharedEntity'),cb=$('intelSharedDocumented'),list=$('intelSharedResults');list.replaceChildren();
 if(!sel.value)return;
 list.append(intelEl('p','','Looking for shared neighbors…'));
 try{
  const r=await api(`/api/projects/${encodeURIComponent(activeProjectId)}/graph-intelligence/shared?entity_id=${encodeURIComponent(sel.value)}&documented_only=${cb.checked}`);
  list.replaceChildren();
  for(const candidate of r.matches){
   const {row,body}=intelRow(`${candidate.entity.label} · ${candidate.entity.type}`,
    `${candidate.sharedCount} mutual neighbor(s) · ${candidate.fullySourcedPaths} source-backed path(s)${candidate.directlyConnected?' · already connected':''}`);
   body.append(intelEvidenceDetails(candidate.sharedNeighbors.map(x=>({...x,edges:x.evidence}))));
   row.append(intelButton('Highlight',()=>intelHighlight([sel.value,candidate.entity.id,...candidate.sharedNeighbors.map(x=>x.entity.id)])));
   list.append(row);
  }
  if(!r.matches.length)list.append(intelEl('div','atlas-intel-empty','No shared-neighbor matches.'));
 }catch(err){list.replaceChildren(intelEl('div','atlas-intel-empty',err.message||'Analysis failed'))}
}
function intelRenderShared(){
 intelNote('Compare one entity against other entities by the neighbors they share, with individual supporting graph records.');
 const controls=intelEl('div','atlas-intel-controls');
 const s=intelControlSelect('Focus entity','intelSharedEntity',selected?.kind==='node'?selected.id:project.nodes[0]?.id);
 const cb=document.createElement('input');cb.type='checkbox';cb.id='intelSharedDocumented';
 const label=intelEl('label','atlas-intel-toggle');label.append(cb,document.createTextNode('Source-backed documented only'));
 controls.append(s.div,label,intelButton('Find overlaps',()=>void intelRunShared(),'atlas-intel-primary'));intelContent.append(controls);
 const results=intelEl('div','atlas-intel-list');results.id='intelSharedResults';intelContent.append(results);
 if(project.nodes.length)void intelRunShared();else intelEmpty('Add entities to begin.');
}
// Atlas v0.30.8: explicit, evidence-linked and reversible entity resolution.
const intelResolvePath=(suffix)=>`/api/projects/${encodeURIComponent(activeProjectId)}/entity-resolution/${suffix}`;
function intelResolutionField(label, id, nodes, defaultId){
 const field=intelEl('div','atlas-intel-field'), caption=intelEl('label','',label), select=document.createElement('select');
 select.id=id;caption.htmlFor=id;
 for(const n of nodes){const opt=document.createElement('option');opt.value=n.id;opt.textContent=`${n.label} · ${n.type} · ${n.id}`;select.append(opt)}
 if(defaultId)select.value=defaultId;
 field.append(caption,select);return {field,select};
}
async function intelResolutionReload(){
 const id=activeProjectId;
 await activateServerProject(id);
 await intelOpen('resolve');
}
function intelRenderResolution(){
 intelNote('Matching identifiers are duplicate research leads, not verified identities. Atlas never merges automatically. The source record will be removed; its original metadata and evidence links are preserved in a reversible journal.');
 const nodes=[...project.nodes].sort((a,b)=>a.label.localeCompare(b.label)||a.id.localeCompare(b.id));
 const controls=intelEl('div','atlas-intel-controls');
 const source=intelResolutionField('Source entity to merge away','intelResolveSource',nodes,nodes[1]?.id);
 const target=intelResolutionField('Retained entity','intelResolveTarget',nodes,nodes[0]?.id);
 const previewOut=intelEl('div','atlas-intel-list');previewOut.id='intelResolutionPreview';
 const recOut=intelEl('div','atlas-intel-list');recOut.id='intelResolutionCandidates';
 const historyOut=intelEl('div','atlas-intel-list');historyOut.id='intelResolutionHistory';
 let reviewed=null;
 function invalidate(){reviewed=null;previewOut.replaceChildren(intelEl('p','atlas-intel-note','Review the impact before approving a merge.'))}
 source.select.onchange=invalidate;target.select.onchange=invalidate;
 async function showPreview(){
  reviewed=null;previewOut.replaceChildren(intelEl('p','atlas-intel-note','Checking linked evidence and active jobs…'));
  try{
   await settleWrites();
   const result=await api(intelResolvePath('preview'),{method:'POST',body:JSON.stringify({
     sourceId:source.select.value,targetId:target.select.value,projectVersion:serverVersion})});
   if(intelTab!=='resolve'||!previewOut.isConnected)return;
   reviewed=result;previewOut.replaceChildren();
   const {row}=intelRow(`${result.source.label} → ${result.target.label}`,
     `${result.redirectedRelationships} relationships rewired · ${result.collapsedSelfRelationships} collapsed self-links`);
   previewOut.append(row);
   previewOut.append(intelEl('p','atlas-intel-note',
     `${result.linkedSources} source record(s) · ${result.linkedCollections} collection(s) · ${result.linkedObservations} observation(s) retargeted. Original evidence remains in the merge journal.`));
   const details=intelEl('details','atlas-intel-evidence');details.append(intelEl('summary','','Inspect original supporting relationships'));
   for(const e of result.originalRelationships){
    details.append(intelEl('p','',`${e.id}: ${e.source} → ${e.target} · ${e.label} · ${e.confidence}`));
    if(e.citation)details.append(intelEl('p','','Citation: '+e.citation));
    if(e.url)details.append(intelEl('p','','Source: '+e.url));
   }
   previewOut.append(details);
   const field=intelEl('div','atlas-intel-field'),lbl=intelEl('label','','Analyst reason for merging'),reason=document.createElement('textarea');
   reason.id='intelResolutionReason';reason.rows=2;reason.maxLength=500;reason.placeholder='Explain why the evidence supports consolidating these graph records';
   field.append(lbl,reason);lbl.htmlFor=reason.id;previewOut.append(field);
   const acknowledgment=intelEl('label','atlas-intel-toggle'),check=document.createElement('input');
   check.id='intelResolutionConfirm';check.type='checkbox';acknowledgment.append(check,document.createTextNode('I reviewed the evidence and approve this graph change'));
   previewOut.append(acknowledgment);
   previewOut.append(intelButton('Apply reviewed merge',async()=>{
    if(!reviewed||!check.checked||reason.value.trim().length<10)return toast('Enter a reason and confirm the reviewed merge.');
    try{
     await settleWrites();
     const result=await api(intelResolvePath('merge'),{method:'POST',body:JSON.stringify({
      sourceId:reviewed.source.id,targetId:reviewed.target.id,projectVersion:reviewed.projectVersion,
      previewToken:reviewed.previewToken,reason:reason.value.trim(),confirmed:true})});
     toast('Entity merge saved at revision '+result.version+' · recovery snapshot created');
     await intelResolutionReload();
    }catch(err){previewOut.append(intelEl('p','atlas-intel-note','Merge rejected: '+err.message+' · refresh the preview if necessary.'))}
   },'atlas-intel-primary'));
  }catch(err){previewOut.replaceChildren(intelEl('div','atlas-intel-empty',err.message||'Unable to preview merge'))}
 }
 controls.append(source.field,target.field,intelButton('Preview merge',()=>void showPreview(),'atlas-intel-primary'));
 intelContent.append(controls);intelSection('Review proposed merge');intelContent.append(previewOut);invalidate();
 intelSection('Possible duplicate records');intelContent.append(recOut);
 intelSection('Merge and reversal history');intelContent.append(historyOut);
 if(nodes.length<2)intelEmpty('At least two graph entities are required for entity resolution.');
 void (async()=>{
  try{
   const [candidates,history]=await Promise.all([
    api(intelResolvePath('suggestions?limit=50')),api(intelResolvePath('history?limit=20'))]);
   if(intelTab!=='resolve'||!recOut.isConnected)return;
   recOut.replaceChildren();
   for(const item of candidates.suggestions){
    const {row}=intelRow(`${item.sourceLabel} ↔ ${item.targetLabel}`,
      `${item.type} · ${item.basis} · analyst review required`);
    row.append(intelButton('Review pair',()=>{source.select.value=item.sourceId;target.select.value=item.targetId;invalidate();void showPreview()}));
    recOut.append(row);
   }
   if(!candidates.suggestions.length)recOut.append(intelEl('p','atlas-intel-note','No exact identifier or canonical-value matches. You can still select two entities manually.'));
   if(candidates.truncated)recOut.append(intelEl('p','atlas-intel-note','Showing only the first 50 candidates.'));
   historyOut.replaceChildren();
   for(const entry of history){
    const {row}=intelRow(`${entry.sourceId} → ${entry.targetId}`,
      `${entry.undoneAt?'Reversed':'Merged'} · revision ${entry.appliedVersion} · ${entry.reason}`);
    row.append(intelButton('Inspect original evidence',async()=>{
     try{
      const detail=await api(intelResolvePath('merges/'+encodeURIComponent(entry.id)));
      const evidence=intelEl('details','atlas-intel-evidence');evidence.open=true;
      evidence.append(intelEl('summary','','Original archived record'));
      const n=detail.originalEntity;
      evidence.append(intelEl('p','',`${n.label} · ${n.type} · ${n.id}`));
      if(n.citation)evidence.append(intelEl('p','','Original citation: '+n.citation));
      if(n.url)evidence.append(intelEl('p','','Original source URL: '+n.url));
      for(const e of detail.originalRelationships){
       evidence.append(intelEl('p','',`${e.id} · ${e.source} → ${e.target} · ${e.label} · ${e.confidence} · ${e.citation||e.url||'No citation'}`));
      }
      if(detail.relationshipsTruncated)evidence.append(intelEl('p','','Showing first 100 original relationships; the full journal is retained in the database.'));
      const old=row.querySelector('details');if(old)old.remove();row.append(evidence);
     }catch(err){toast('Original evidence unavailable: '+err.message)}
    }));
    if(!entry.undoneAt&&entry.appliedVersion===serverVersion){
     row.append(intelButton('Undo merge',async()=>{
      if(!confirm('Reverse this merge? Atlas will reject reversal if evidence changed.'))return;
      try{await settleWrites();await api(intelResolvePath('merges/'+encodeURIComponent(entry.id)+'/undo'),{
       method:'POST',body:JSON.stringify({projectVersion:serverVersion,confirmed:true})});
       toast('Merge reversed; original graph records restored');await intelResolutionReload();
      }catch(err){toast('Cannot reverse merge: '+err.message)}
     }));
    }
    historyOut.append(row);
   }
   if(!history.length)historyOut.append(intelEl('p','atlas-intel-note','No entity merges recorded.'));
  }catch(err){if(intelTab==='resolve'&&recOut.isConnected)recOut.replaceChildren(intelEl('p','atlas-intel-note','Resolution records unavailable: '+err.message))}
 })();
}
function intelRender(){
 intelTabs.replaceChildren();intelContent.replaceChildren();
 for(const [id,title] of intelViews){const b=intelEl('button','atlas-intel-tab'+(intelTab===id?' active':''),title);
  b.type='button';b.setAttribute('aria-current',String(intelTab===id));b.onclick=()=>{intelTab=id;intelRender()};intelTabs.append(b)}
 if(!intelOverview){intelEmpty('Choose a saved investigation to analyze.');return}
 if(intelTab==='overview')intelRenderOverview();
 if(intelTab==='paths')intelRenderPath();
 if(intelTab==='shared')intelRenderShared();
 if(intelTab==='clusters')intelRenderClusters();
 if(intelTab==='candidates')intelRenderCandidates();
 if(intelTab==='resolve')intelRenderResolution();
 $('atlasIntelStatus').textContent=intelTab==='resolve' ? `${project.title} · revision ${serverVersion} · merges require analyst approval` : `${project.title} · database revision ${intelOverview.version} · read-only analysis`;
}
async function intelOpen(tab='overview'){
 if(!activeProjectId){toast('Open a database project first');return}
 intelTab=intelViews.some(v=>v[0]===tab)?tab:'overview';intelBackdrop.hidden=false;
 intelContent.replaceChildren(intelEl('p','','Loading saved network analysis…'));
 try{
  await settleWrites();
  const id=activeProjectId;
  intelOverview=await api(`/api/projects/${encodeURIComponent(id)}/graph-intelligence`);
  if(activeProjectId!==id){intelClose();return}
  intelProject=id;intelRender();
 }catch(err){intelContent.replaceChildren(intelEl('div','atlas-intel-empty','Unable to analyze the saved project: '+(err.message||err)))}
}
const intelGraphMenu=opsMenuRefs.find(x=>x.button.textContent==='Graph');
if(intelGraphMenu){
 const btn=document.createElement('button');btn.className='atlas-menu-item';btn.type='button';btn.setAttribute('role','menuitem');
 btn.append(intelEl('span','','Graph intelligence'),intelEl('small','','Paths / overlaps / clusters'));
 btn.onclick=()=>{opsCloseMenus();void intelOpen()};intelGraphMenu.popup.append(btn);
}
const intelLaunch=intelButton('Network analysis',()=>void intelOpen(),'atlas-intel-trigger');
intelLaunch.title='Analyze network relationships and review structural overlap without creating links';
$('canvaswrap').append(intelLaunch);
const intelPriorOpsExecute=opsExecute;
opsCompletions.push('intel overview','intel path','intel shared','intel clusters','intel candidates','graph analyze');
opsExecute=async function(raw){
 const args=opsTokens(String(raw||'').trim());const cmd=(args[0]||'').toLowerCase();
 if(cmd!=='intel'&&!(cmd==='graph'&&(args[1]||'').toLowerCase()==='analyze')){
  await intelPriorOpsExecute(raw);
  if(cmd==='help')opsPrint('GRAPH INTELLIGENCE\n  intel overview            Network metrics and top nodes\n  intel path               Shortest-path finder\n  intel shared             Shared-neighbor analysis\n  intel clusters           Components and structural clusters\n  intel candidates         Evidence-backed research leads\n  graph analyze            Open graph intelligence');
  return;
 }
 const mode=cmd==='graph'?'overview':(args[1]||'overview').toLowerCase();
 const tab={overview:'overview',path:'paths',shared:'shared',clusters:'clusters',candidates:'candidates'}[mode];
 if(!tab){opsPrint('Usage: intel overview|path|shared|clusters|candidates','error');return}
 opsPrint('atlas > '+String(raw||'').trim(),'prompt');await intelOpen(tab);
 opsPrint('Graph intelligence opened. Findings are read-only and require verification.','success');
};
// New visual controls reuse Blacksite styling; use a dedicated launcher rather than changing saved graph data.
if(typeof opsBrandCaption!=='undefined' && opsBrandCaption)opsBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · v0.15';

// Atlas v0.16: bounded background transform chains with explicit analyst approval.
const wfOverlay=document.createElement('div');wfOverlay.className='atlas-workflow-backdrop';wfOverlay.hidden=true;
wfOverlay.innerHTML=`<section class="atlas-workflow-dialog" role="dialog" aria-modal="true" aria-labelledby="wfTitle">
 <header class="atlas-wf-head"><div><div class="atlas-wf-eyebrow">ATLAS / RESEARCH AUTOMATION</div><h2 id="wfTitle">Workflow Engine</h2><p>Run bounded passive transforms. No findings enter your graph until you approve them.</p></div><button type="button" class="atlas-wf-close" id="wfClose" aria-label="Close workflows">✕</button></header>
 <div class="atlas-wf-body"><section class="atlas-wf-panel"><label class="atlas-wf-label" for="wfTemplate">Workflow template</label><select class="atlas-wf-select" id="wfTemplate"></select><p id="wfDescription" class="atlas-wf-description"></p>
 <label class="atlas-wf-label">Source entities · maximum 4</label><div class="atlas-wf-entities" id="wfEntities"></div>
 <label class="atlas-wf-label" for="wfRetries">Transient failure retries</label><select class="atlas-wf-select" id="wfRetries"><option value="0">None</option><option value="1" selected>1 retry</option><option value="2">2 retries</option></select>
 <div class="atlas-wf-actions"><button class="atlas-wf-btn primary" id="wfStart">Run workflow</button><button class="atlas-wf-btn" id="wfRefresh">Refresh</button></div><p id="wfNotice" class="atlas-wf-status" role="status"></p><label class="atlas-wf-label">Recent runs</label><div id="wfHistory" class="atlas-wf-history"></div>
 </section><section class="atlas-wf-panel"><div id="wfDetail" class="atlas-wf-details"><p class="atlas-wf-notice">Select a workflow run to inspect results and approve individual findings.</p></div></section></div>
 <footer class="atlas-wf-footer"><span>Authenticated · Rate-limited · Source-linked</span><span>Existing saved entities only · Max 4 subjects</span></footer></section>`;
document.body.append(wfOverlay);
const wfEl=id=>document.getElementById(id);
const wfElement=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=String(text);return el};
const wfButton=(text,func,variant='')=>{const el=wfElement('button','atlas-wf-btn '+variant,text);el.type='button';el.onclick=func;return el};
let wfCatalog=[],wfRunId=null,wfProjectId=null,wfTimer=null,wfCurrentStatus=null;
const wfNote=text=>{wfEl('wfNotice').textContent=String(text||'')};
const wfPath=(suffix='')=>`/api/projects/${encodeURIComponent(activeProjectId)}/workflows${suffix}`;
function wfClose(){wfOverlay.hidden=true;if(wfTimer){clearInterval(wfTimer);wfTimer=null}}
wfEl('wfClose').onclick=wfClose;
wfOverlay.addEventListener('pointerdown',ev=>{if(ev.target===wfOverlay)wfClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!wfOverlay.hidden){wfClose();ev.stopImmediatePropagation()}},true);
function wfSelectNodes(){
 const template=wfCatalog.find(t=>t.id===wfEl('wfTemplate').value);if(!template)return;
 wfEl('wfDescription').textContent=template.description+' Steps: '+template.steps.join(' → ');
 const root=wfEl('wfEntities');root.replaceChildren();
 const matches=project.nodes.filter(n=>n.type===template.entityType);
 if(!matches.length){root.append(wfElement('p','atlas-wf-notice','No '+template.entityType+' entities in this investigation.'));return}
 for(const node of matches.slice(0,200)){
  const row=wfElement('label','atlas-wf-entity'),c=document.createElement('input');c.type='checkbox';c.value=node.id;
  c.checked=opsSelected.has(node.id) || selected?.id===node.id;
  c.onchange=()=>{if(root.querySelectorAll('input:checked').length>4){c.checked=false;wfNote('Maximum 4 entities per run.')}};
  row.append(c,wfElement('span','',node.label+' · '+node.id.slice(0,8)));root.append(row);
 }
}
function wfRenderHistory(rows){
 const root=wfEl('wfHistory');root.replaceChildren();
 if(!rows.length){root.append(wfElement('p','atlas-wf-notice','No workflow runs yet.'));return}
 for(const row of rows){
  const b=wfElement('button',row.id===wfRunId?'active':'');const name=wfCatalog.find(t=>t.id===row.template)?.label||row.template;
  b.append(wfElement('span','',name+' · '+row.inputs.length+' subject(s)'),wfElement('small','',row.status.replace('_',' ')));
  b.onclick=()=>{wfRunId=row.id;void wfRefresh()};root.append(b);
 }
}
async function wfRefresh(){
 if(wfOverlay.hidden||!activeProjectId)return;
 try{
  const runs=await api(wfPath());wfRenderHistory(runs);
  if(!wfRunId&&runs.length)wfRunId=runs[0].id;
  if(wfRunId){const detail=await api(wfPath('/'+encodeURIComponent(wfRunId)));wfRenderDetail(detail)}
 }catch(err){wfNote('Workflow API: '+err.message)}
}
function wfRenderDetail(run){
 wfCurrentStatus=run.status;
 const root=wfEl('wfDetail');root.replaceChildren();
 const heading=wfElement('div','atlas-wf-metrics');
 for(const [key,value] of [['State',run.status],['Steps',`${run.stepCount}/${run.totalSteps}`],['Findings',run.findingCount],['Imported',run.approvedCount]]){
  const span=wfElement('span');span.append(wfElement('b','',value),wfElement('span','', ' · '+key));heading.append(span);
 }root.append(heading);
 if(['queued','running'].includes(run.status))root.append(wfButton(run.cancelRequested?'Cancelling…':'Cancel run',async()=>{
  try{await api(wfPath('/'+encodeURIComponent(run.id)+'/cancel'),{method:'POST'});wfNote('Cancellation requested.');await wfRefresh()}catch(e){wfNote(e.message)}
 }));
 if(['failed','cancelled','interrupted'].includes(run.status))root.append(wfButton('Retry as a new run',async()=>{
  try{const next=await api(wfPath('/'+encodeURIComponent(run.id)+'/retry'),{method:'POST'});wfRunId=next.id;wfNote('New run started.');await wfRefresh()}catch(e){wfNote(e.message)}
 }));
 const steps=wfElement('div','atlas-wf-steps');
 for(const entry of run.steps){const line=wfElement('div','atlas-wf-step');line.append(wfElement('span','',entry.provider+' · '+entry.subject),wfElement('small','',entry.status+' · '+entry.attempts+' attempt(s)'));steps.append(line)}
 root.append(wfElement('label','atlas-wf-label','Execution steps'),steps);
 for(const err of run.errors)root.append(wfElement('p','atlas-wf-notice',`${err.step} · ${err.message}`));
 if(run.status==='awaiting_review'){
  root.append(wfElement('label','atlas-wf-label','Select findings for graph import (unchecked by default)'));
  const findings=wfElement('div','atlas-wf-findings');
  for(const [i,f] of run.findings.entries()){
   const row=wfElement('label','atlas-wf-finding'),check=document.createElement('input');check.type='checkbox';check.value=String(i);
   const body=wfElement('div');body.append(wfElement('strong','',f.relation+' → '+f.label),wfElement('span','',`${f.provider} · ${f.citation}`));
   if(f.parentKey)body.append(wfElement('span','',`Via ${f.parentKey.slice(3)} · requires approving the DNS IP finding`));
   if(f.notes)body.append(wfElement('small','',f.notes));
   if(f.sourceUrl){const link=wfElement('a','',f.sourceUrl);link.href=f.sourceUrl;link.target='_blank';link.rel='noopener noreferrer';body.append(link)}
   row.append(check,body);findings.append(row);
   if(f.parentKey)check.addEventListener('change',()=>{
    if(!check.checked)return;
    const parent=run.findings.findIndex(other=>other.entityId===f.entityId&&
      other.type==='IP Address'&&other.label===f.parentKey.slice(3)&&!other.parentKey);
    if(parent>=0){const input=[...findings.querySelectorAll('input')].find(el=>Number(el.value)===parent);
      if(input)input.checked=true}
   });
  }
  // Deselecting a DNS parent must also deselect its IP-derived evidence.
  for(const [i,f] of run.findings.entries()){
   if(f.parentKey||f.type!=='IP Address')continue;
   const input=[...findings.querySelectorAll('input')].find(el=>Number(el.value)===i);
   if(input)input.addEventListener('change',()=>{
    if(input.checked)return;
    for(const [j,child] of run.findings.entries())if(child.entityId===f.entityId&&child.parentKey==='ip:'+f.label){
     const dependent=[...findings.querySelectorAll('input')].find(el=>Number(el.value)===j);
     if(dependent)dependent.checked=false;
    }
   });
  }root.append(findings);
  const actions=wfElement('div','atlas-wf-actions');
  actions.append(wfButton('Import approved findings',async()=>{
   const indices=[...findings.querySelectorAll('input:checked')].map(x=>Number(x.value));
   if(!indices.length){wfNote('Select at least one finding, or dismiss the run.');return}
   await wfApprove(run.id,indices);
  },'primary'),wfButton('Dismiss findings',()=>wfApprove(run.id,[])));
  root.append(actions);
  root.append(wfElement('p','atlas-wf-notice','These are source observations. Shared identifiers, hosting, or usernames do not prove common ownership, account control or identity.'));
 }else if(run.findings.length){root.append(wfElement('p','atlas-wf-notice',`${run.findings.length} staged findings. Review is available only when the run is awaiting approval.`))}
 if(!run.findings.length&&run.status==='completed')root.append(wfElement('p','atlas-wf-notice','No supported public findings. The graph was not changed.'));
}
async function wfApprove(id,indices){
 try{
  await settleWrites();
  const result=await api(wfPath('/'+encodeURIComponent(id)+'/approve'),{method:'POST',body:JSON.stringify({indices,projectVersion:serverVersion})});
  wfNote(`Review completed · ${result.imported} relationship(s) imported.`);
  await activateServerProject(activeProjectId);
  await wfRefresh();
 }catch(error){wfNote('Approval failed: '+error.message+' · Reload the latest project before retrying.')}
}
async function wfStart(){
 try{
  await settleWrites();
  const ids=[...wfEl('wfEntities').querySelectorAll('input:checked')].map(el=>el.value);
  if(!ids.length){wfNote('Choose at least one source entity.');return}
  const row=await api(wfPath(),{method:'POST',body:JSON.stringify({template:wfEl('wfTemplate').value,entityIds:ids,maxRetries:Number(wfEl('wfRetries').value)})});
  wfRunId=row.id;wfNote('Workflow queued. Results will require approval.');await wfRefresh();
 }catch(err){wfNote('Unable to start workflow: '+err.message)}
}
wfEl('wfStart').onclick=wfStart;wfEl('wfRefresh').onclick=()=>void wfRefresh();wfEl('wfTemplate').onchange=wfSelectNodes;
async function wfOpen(){
 if(!activeProjectId){toast('Open an investigation first');return}
 wfOverlay.hidden=false;
 if(wfProjectId!==activeProjectId){wfProjectId=activeProjectId;wfRunId=null}
 try{wfCatalog=await api('/api/workflows/catalog');wfEl('wfTemplate').replaceChildren();
  for(const row of wfCatalog){const option=document.createElement('option');option.value=row.id;option.textContent=row.label;wfEl('wfTemplate').append(option)}
  const selection=project.nodes.find(n=>opsSelected.has(n.id)||selected?.id===n.id);
  if(selection){const matching=wfCatalog.find(x=>x.entityType===selection.type);if(matching)wfEl('wfTemplate').value=matching.id}
  wfSelectNodes();await wfRefresh();
  if(wfTimer)clearInterval(wfTimer);
  wfTimer=setInterval(()=>{if(!wfOverlay.hidden&&['queued','running'].includes(wfCurrentStatus))void wfRefresh()},2500);
 }catch(err){wfNote('Unable to load workflows: '+err.message)}
}
// Dedicated menu and console commands; no Bash/Zsh execution.
opsMenu('Workflows', [['Open workflow engine',()=>void wfOpen(),''],['Recent workflow runs',()=>void wfOpen(),'']]);
const wfConsoleOriginal=opsExecute;
opsExecute=async function(raw){
 const args=opsTokens(String(raw||'').trim());
 if((args[0]||'').toLowerCase()!=='workflow')return wfConsoleOriginal(raw);
 opsPrint('atlas > '+raw,'prompt');
 const sub=(args[1]||'open').toLowerCase();
 if(sub==='open'||sub==='list'){await wfOpen();opsPrint('Workflow engine opened');return}
 if(sub==='run'){
  await wfOpen();const name=(args[2]||'').toLowerCase();
  if(name){const option=[...wfEl('wfTemplate').options].find(o=>o.value===name);if(!option)return opsPrint('Unknown workflow template. Type workflow list.','error');wfEl('wfTemplate').value=name;wfSelectNodes()}
  opsPrint('Choose source entities and confirm Run workflow in the panel.');return;
 }
 return opsPrint('Usage: workflow open | list | run <template>','error');
};
opsCompletions.push('workflow open','workflow list','workflow run domain-footprint','workflow run username-profiles','workflow run email-infrastructure','workflow run phone-metadata');
const wfAction=wfButton('Workflows',()=>void wfOpen());wfAction.title='Open bounded passive research workflow engine';opsControls.append(wfAction);

// Atlas v0.17 Case Management. All writes use authenticated API and explicit review.
// No arbitrary shell commands; no dynamic user content inserted as HTML.
const caseOverlay=document.createElement('div');caseOverlay.className='atlas-case-overlay';caseOverlay.hidden=true;
caseOverlay.innerHTML=`<section class="atlas-case-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasCaseTitle"><div class="atlas-case-head"><div><strong id="atlasCaseTitle">CASE MANAGEMENT</strong><small id="atlasCaseSubtitle">Snapshots · Sources · Provenance · Compare · Reports</small></div><button class="atlas-case-btn" type="button" id="atlasCaseClose" aria-label="Close case manager">✕ Close</button></div><div class="atlas-case-tabs" role="tablist" id="atlasCaseTabs"></div><div class="atlas-case-body" id="atlasCaseBody"></div><div class="atlas-case-footer"><span>ATLAS / CASE MANAGEMENT</span><span id="atlasCaseStatus" role="status">Ready</span></div></section>`;
document.body.append(caseOverlay);
const caseBody=document.getElementById('atlasCaseBody'),caseStatus=document.getElementById('atlasCaseStatus');
const caseTabs=[['overview','Investigation'],['snapshots','Snapshots'],['collections','Collections'],['sources','Sources'],['provenance','Provenance'],['compare','Compare'],['report','Report'],['briefings','Briefings']];
let caseActiveTab='overview';
function caseE(tag,cls,text){const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=String(text);return el}
function caseButton(label,cb,kind=''){const b=caseE('button','atlas-case-btn '+kind,label);b.type='button';b.onclick=cb;return b}
function caseRow(title,subtitle,buttons=[]){const row=caseE('div','atlas-case-row'),left=caseE('div');left.append(caseE('strong','',title),caseE('small','',subtitle));const actions=caseE('div','atlas-case-actions');for(const b of buttons)actions.append(b);row.append(left,actions);return row}
function caseField(label,placeholder='',multiline=false){const wrap=caseE('div','atlas-case-field'),caption=caseE('label','',label),input=document.createElement(multiline?'textarea':'input');if(!multiline)input.type='text';input.placeholder=placeholder;wrap.append(caption,input);return {wrap,input}}
function caseHint(text){return caseE('p','atlas-case-note',text)}
function caseMessage(text){caseStatus.textContent=text}
function casePath(suffix=''){return `/api/projects/${encodeURIComponent(activeProjectId)}${suffix}`}
function caseClose(){caseOverlay.hidden=true}
document.getElementById('atlasCaseClose').onclick=caseClose;
caseOverlay.addEventListener('pointerdown',ev=>{if(ev.target===caseOverlay)caseClose()});
function caseOpen(tab='overview'){if(!activeProjectId){toast('Open a project first');return}caseActiveTab=tab;caseOverlay.hidden=false;void caseRender()}
async function caseRender(){
 const tabs=document.getElementById('atlasCaseTabs');tabs.replaceChildren();
 for(const [id,title] of caseTabs){const b=caseButton(title,()=>{caseActiveTab=id;void caseRender()});b.className=id===caseActiveTab?'active':'';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(id===caseActiveTab));tabs.append(b)}
 caseBody.replaceChildren();caseMessage('Ready');
 try{
  if(caseActiveTab==='overview')return caseOverview();
  if(caseActiveTab==='snapshots')return await caseSnapshots();
  if(caseActiveTab==='collections')return await caseCollections();
  if(caseActiveTab==='sources')return await caseSources();
  if(caseActiveTab==='provenance')return await caseProvenance();
  if(caseActiveTab==='compare')return await caseCompare();
  if(caseActiveTab==='report')return await caseReport();
  if(caseActiveTab==='briefings')return await caseBriefings();
 }catch(err){caseBody.append(caseHint('Unable to load case information: '+err.message));caseMessage('Error')}
}
function caseOverview(){
 caseBody.append(caseE('h3','',project.title),caseHint(`Project ${activeProjectId} · Revision ${serverVersion} · ${project.nodes.length} entities · ${project.edges.length} relationships.`));
 const area=caseE('div','atlas-case-section');area.append(caseE('h3','','Investigation management'),caseHint('Changes are saved to PostgreSQL. Use snapshots for recovery and export JSON for portable backups.'));
 const actions=caseE('div','atlas-case-actions');actions.append(caseButton('Save case snapshot',()=>caseOpen('snapshots'),'primary'),caseButton('Printable report',()=>caseOpen('report')),caseButton('Export JSON backup',()=>$('exportJson').click()));area.append(actions);caseBody.append(area);
 const danger=caseE('div','atlas-case-section');danger.append(caseE('h3','','Danger zone'),caseHint('Deleting a project permanently removes its graph, saved collections, snapshots, source records, and workflow history. Export a backup first.'));
 danger.append(caseButton('Delete investigation…',()=>void caseDeleteProjectDialog(),'danger'));caseBody.append(danger);
}
async function caseDeleteProjectDialog(){
 try{await settleWrites()}catch(err){caseMessage('Save or export unsaved changes first: '+err.message);return}
 caseBody.replaceChildren();caseBody.append(caseE('h3','','Delete investigation'),caseE('div','atlas-case-warning','This action permanently deletes this investigation and its saved records. It cannot be undone in Atlas.'));
 caseBody.append(caseHint('Type the exact project name to confirm: '+project.title));
 const {wrap,input}=caseField('Confirmation name','Exact investigation name');caseBody.append(wrap);
 const actions=caseE('div','atlas-case-actions');
 actions.append(caseButton('Export JSON first',()=>$('exportJson').click()));
 const confirm=caseButton('Permanently delete',async()=>{
  if(input.value!==project.title){caseMessage('The confirmation name does not match');return}
  if(!window.confirm('Final confirmation: permanently delete '+project.title+' and all its records?'))return;
  confirm.disabled=true;
  try{await api(casePath(),{method:'DELETE',body:JSON.stringify({title:project.title,projectVersion:serverVersion})});
   serverReady=false;activeProjectId=null;serverVersion=null;desiredSnapshot=null;
   let list=await api('/api/projects');let next=list[0];
   if(!next)next=await api('/api/projects',{method:'POST',body:JSON.stringify({title:'Untitled research'})});
   caseClose();await activateServerProject(next.id);toast('Investigation deleted');
  }catch(err){caseMessage('Deletion failed: '+err.message);confirm.disabled=false}
 },'danger');actions.append(confirm,caseButton('Cancel',()=>void caseRender()));caseBody.append(actions);input.focus();
}
async function caseSnapshots(){
 const section=caseE('div','atlas-case-section');section.append(caseE('h3','','Save a recoverable case snapshot'),caseHint('A snapshot captures the current graph and its source metadata at one database revision.'));
 const name=caseField('Snapshot name','Before research enrichment');const note=caseField('Notes (optional)','Purpose and context for this snapshot',true);section.append(name.wrap,note.wrap);
 section.append(caseButton('Create snapshot',async()=>{try{await settleWrites();const title=name.input.value.trim();if(!title)return caseMessage('Enter a snapshot name');await api(casePath('/snapshots'),{method:'POST',body:JSON.stringify({name:title,note:note.input.value,projectVersion:serverVersion})});await caseRender();caseMessage('Snapshot saved')}catch(err){caseMessage('Unable to save: '+err.message)}},'primary'));
 caseBody.append(section,caseE('h3','','Saved snapshots'));
 const rows=await api(casePath('/snapshots'));
 if(!rows.length)caseBody.append(caseHint('No snapshots recorded yet.'));
 for(const s of rows){caseBody.append(caseRow(s.name,`${s.note||'No notes'} · ${s.entities} entities · revision ${s.graphVersion} · ${s.createdAt}`, [caseButton('Restore…',async()=>{
  if(!window.confirm(`Restore "${s.name}"? Atlas will save a recovery snapshot of your current graph first.`))return;
  try{await settleWrites();await api(casePath('/snapshots/'+encodeURIComponent(s.id)+'/restore'),{method:'POST',body:JSON.stringify({projectVersion:serverVersion})});await activateServerProject(activeProjectId);await caseRender();caseMessage('Snapshot restored; previous graph backed up')}catch(err){caseMessage('Restore failed: '+err.message)}
 })]))}
}
async function caseCollections(){
 const area=caseE('div','atlas-case-section');area.append(caseE('h3','','Create a named graph collection'),caseHint(`Currently selected: ${opsSelected.size} nodes. Collections remember the IDs of selected entities; they do not duplicate the research graph.`));
 const name=caseField('Collection name','Infrastructure cluster');area.append(name.wrap);
 area.append(caseButton('Save selected nodes as collection',async()=>{try{await settleWrites();if(!opsSelected.size)return caseMessage('Select some graph nodes first');const title=name.input.value.trim();if(!title)return caseMessage('Enter a collection name');await api(casePath('/collections'),{method:'POST',body:JSON.stringify({name:title,entityIds:[...opsSelected],projectVersion:serverVersion})});await caseRender();caseMessage('Collection saved')}catch(err){caseMessage(err.message)}},'primary'));
 caseBody.append(area,caseE('h3','','Saved collections'));
 const rows=await api(casePath('/collections'));if(!rows.length)caseBody.append(caseHint('No collections saved yet.'));
 for(const c of rows)caseBody.append(caseRow(c.name,`${c.entityIds.length} entities · ${c.createdAt}`,[caseButton('Select on graph',()=>{opsSetSelection(c.entityIds);caseClose();toast(`${c.entityIds.length} nodes selected`)}),caseButton('Delete',async()=>{if(!confirm('Delete only the saved collection "'+c.name+'"? The underlying nodes stay in the graph.'))return;try{await api(casePath('/collections/'+encodeURIComponent(c.id)),{method:'DELETE'});await caseRender()}catch(err){caseMessage(err.message)}},'danger')]));
}
async function caseSources(){
 const area=caseE('div','atlas-case-section');area.append(caseE('h3','','Register research source'),caseHint('Record a source independent of an individual graph edge. Link it to selected entities if needed.'));
 const title=caseField('Source title','Document title / archive reference');const url=caseField('Public source URL (optional)','https://...');const citation=caseField('Citation / bibliographic reference','Publisher, title, date, page');const notes=caseField('Research notes','What does this source actually establish?',true);area.append(title.wrap,url.wrap,citation.wrap,notes.wrap);
 area.append(caseButton('Register source',async()=>{try{if(!title.input.value.trim())return caseMessage('Enter a source title');await api(casePath('/sources'),{method:'POST',body:JSON.stringify({title:title.input.value.trim(),url:url.input.value.trim(),citation:citation.input.value.trim(),notes:notes.input.value,entityIds:[...opsSelected]})});await caseRender();caseMessage('Source registered')}catch(err){caseMessage('Cannot register source: '+err.message)}},'primary'));
 caseBody.append(area,caseE('h3','','Case source register'));
 const rows=await api(casePath('/sources'));if(!rows.length)caseBody.append(caseHint('No manually registered sources. Graph edge citations are still available in reports.'));
 for(const s of rows){const buttons=[];if(s.url){const open=caseButton('Open source',()=>window.open(s.url,'_blank','noopener,noreferrer'));buttons.push(open)}caseBody.append(caseRow(s.title,`${s.citation||s.url||'No citation'} · ${s.entityIds.length} linked entities · ${s.notes||'No notes'}`,buttons))}
}
// v0.29.3 — Explicit, local-only evidence integrity checkpoints and audit review.
// No background hashing and no externally certified chain-of-custody claims.
async function caseProvenance(){
 const pid=activeProjectId,version=serverVersion;
 const data=await api(`/api/projects/${encodeURIComponent(pid)}/provenance`);
 if(activeProjectId!==pid||serverVersion!==version||caseActiveTab!=='provenance'||caseOverlay.hidden)return;
 caseBody.append(caseE('h3','','Evidence provenance & audit'));
 caseBody.append(caseHint('SHA-256 covers saved Atlas records, including original URLs and notes. Checkpoints are explicit and stored locally. They detect differences, not external source authenticity or legally certified chain of custody.'));
 const summary=caseE('div','atlas-case-summary');
 summary.append(caseE('strong','','Current saved evidence fingerprint'));
 summary.append(caseE('code','atlas-case-digest',data.sha256));
 summary.append(caseE('small','',`${data.recordCount} records · ${data.counts.node} entities · ${data.counts.edge} relationships · ${data.counts.source} sources · ${data.counts.observation} observations · graph revision ${data.projectVersion}`));
 caseBody.append(summary);
 const seal=caseE('section','atlas-case-section');seal.append(caseE('h3','','Save an integrity checkpoint'));
 seal.append(caseHint('A checkpoint saves a fingerprint of this exact database state and links it to previous checkpoints. Create one before exporting, sharing, or making important edits.'));
 const note=caseField('Checkpoint annotation (optional)','e.g. Reviewed before report export');note.input.maxLength=240;
 const buttons=caseE('div','atlas-case-actions');const action=caseButton('Create checkpoint',async()=>{
  if(activeProjectId!==pid)return;
  action.disabled=true;
  try{
   await settleWrites();
   if(activeProjectId!==pid||serverVersion!==version){throw new Error('Investigation revision changed. Refresh this panel.')}
   await api(`/api/projects/${encodeURIComponent(pid)}/provenance/checkpoints`,{
    method:'POST',body:JSON.stringify({projectVersion:version,note:note.input.value.trim()})});
   if(activeProjectId===pid&&caseActiveTab==='provenance'){await caseRender();caseMessage('Integrity checkpoint saved')}
  }catch(err){caseMessage('Checkpoint failed: '+err.message);action.disabled=false}
 },'primary');buttons.append(action,caseButton('Refresh verification',()=>void caseRender()));
 seal.append(note.wrap,buttons);caseBody.append(seal);
 caseBody.append(caseE('h3','','Integrity checkpoints'));
 if(!data.checkpoints.length)caseBody.append(caseHint('No checkpoints yet. Historical revisions cannot be verified retroactively.'));
 for(const item of data.checkpoints.slice(0,50)){
  const state={matches_current:'Matches current saved records',historical_revision:'Historical graph revision',different_content:'Saved content differs from checkpoint',chain_broken:'Checkpoint chain integrity failed'}[item.status]||item.status;
  const detail=`${state} · revision ${item.projectVersion} · ${item.recordCount} records · ${item.createdAt}${item.note?' · '+item.note:''}`;
  const row=caseRow(`Checkpoint #${item.id}`,detail);
  row.append(caseE('code','atlas-case-digest',`Evidence ${item.sha256} | Chain ${item.chainSha256}`));
  caseBody.append(row);
 }
 if(data.checkpoints.length>50)caseBody.append(caseHint('Showing 50 newest checkpoints. The entire checkpoint chain was checked.'));
 caseBody.append(caseE('h3','','Saved-record fingerprints'));
 caseBody.append(caseHint('Displayed digests are for original stored records, not shortened report excerpts.'));
 const list=caseE('div','atlas-case-evidence-list');
 for(const item of data.records){
  const row=caseE('div','atlas-case-evidence-row');row.append(caseE('span','',`${item.kind}: ${item.id}`),caseE('code','atlas-case-digest',item.sha256));list.append(row);
 }
 caseBody.append(list);
 if(data.recordsTruncated)caseBody.append(caseHint('Showing the first 150 saved-record fingerprints; the complete investigation is included in the overall fingerprint.'));
 caseBody.append(caseE('h3','','Recent investigation audit events'));
 if(!data.audit.length)caseBody.append(caseHint('No recorded audit events.'));
 for(const entry of data.audit){caseBody.append(caseRow(entry.operation,`${entry.at} · ${entry.details||'No metadata recorded'}`))}
 caseBody.append(caseHint(data.limitations));
}

// v0.29.5 — deliberate, read-only comparison of exactly two saved investigations.
async function caseCompare(){
 const origin=activeProjectId,sourceVersion=serverVersion;
 const section=caseE('section','atlas-case-section atlas-case-comparison');
 section.append(caseE('h3','','Cross-investigation identifier comparison'));
 section.append(caseHint('Choose one other saved investigation explicitly. Atlas compares exact public domain names, public IP addresses and Wikidata Q identifiers. Similar names are not identity proof; optional matching usernames are unverified candidates. No automatic scanning, merging, or graph changes.'));
 const projects=await api('/api/projects');
 if(origin!==activeProjectId||caseActiveTab!=='compare'||caseOverlay.hidden)return;
 const choices=projects.filter(item=>item.id!==origin);
 if(!choices.length){caseBody.append(section,caseHint('Create another saved investigation to compare.'));return}
 const field=caseE('label','atlas-case-compare-field');field.append(caseE('span','','Compare current investigation with'));
 const picker=document.createElement('select');picker.setAttribute('aria-label','Comparison investigation');
 for(const choice of choices)picker.append(new Option(choice.title+' · revision '+choice.version,choice.id));field.append(picker);
 const handleOption=caseE('label','atlas-case-compare-option'),handles=document.createElement('input');handles.type='checkbox';
 handleOption.append(handles,document.createTextNode('Include exact username-text candidates (not verified account matches)'));
 const controls=caseE('div','atlas-case-actions'),output=caseE('div','atlas-case-compare-results');
 const run=caseButton('Compare saved investigations',async()=>{
  if(origin!==activeProjectId||sourceVersion!==serverVersion){caseMessage('Investigation revision changed. Reopen Compare.');return}
  run.disabled=true;output.replaceChildren();caseMessage('Comparing saved evidence…');
  const targetId=picker.value,includeHandleCandidates=handles.checked;
  try{
   await settleWrites();
   if(origin!==activeProjectId||sourceVersion!==serverVersion||caseOverlay.hidden||caseActiveTab!=='compare')throw Error('Investigation changed during comparison; reopen Compare.');
   const result=await api(`/api/projects/${encodeURIComponent(origin)}/investigation/compare`,{
    method:'POST',body:JSON.stringify({targetProjectId:targetId,includeHandleCandidates,limit:100})});
   if(origin!==activeProjectId||sourceVersion!==serverVersion||caseActiveTab!=='compare'||caseOverlay.hidden||picker.value!==targetId||handles.checked!==includeHandleCandidates)return;
   caseRenderCompareResults(output,result);
   caseMessage(`${result.summary.shown} potential overlaps displayed · no data changed`);
  }catch(err){if(origin===activeProjectId&&caseActiveTab==='compare'){output.append(caseHint('Comparison unavailable: '+err.message));caseMessage('Error')}}
  finally{run.disabled=false}
 },'primary');
 const invalidate=()=>{output.replaceChildren();caseMessage('Selection changed. Run a new comparison.')};
 picker.onchange=invalidate;handles.onchange=invalidate;
 controls.append(run);section.append(field,handleOption,controls,output);caseBody.append(section);
}
function caseRenderCompareResults(output,data){
 output.replaceChildren();
 output.append(caseE('div','atlas-case-summary',`${data.summary.overlappingIndicators} shared indicators · ${data.summary.totalEntityPairs} entity pairs · ${data.summary.handleCandidatePairs} unverified handle pairs · ${data.summary.shown} shown`));
 output.append(caseHint(data.methodology));
 if(data.summary.truncated)output.append(caseE('div','atlas-case-warning','Only the first bounded results are shown. Refine investigation data to narrow duplicate indicators.'));
 if(!data.matches.length){output.append(caseHint('No comparable exact public identifiers were found. This does not establish that the investigations are unrelated.'));return}
 const download=caseButton('Download comparison (.txt)',()=>{
  const lines=[`ATLAS CROSS-INVESTIGATION COMPARISON`,`${data.sourceProject.title} (revision ${data.sourceProject.version})`,
   `vs ${data.targetProject.title} (revision ${data.targetProject.version})`,'',
   `Overlapping identifiers: ${data.summary.overlappingIndicators}; entity pairs: ${data.summary.totalEntityPairs}; shown: ${data.summary.shown}`, '',
   data.methodology,''];
  for(const row of data.matches){lines.push(`--- ${row.kind.toUpperCase()}: ${row.canonicalValue} ---`,
   `Basis: ${row.matchBasis} (${row.signal})`,
   `Source entity: ${row.source.id} | ${row.source.type} | ${row.source.label}`,
   `Source citation: ${row.source.citation||'Not recorded'}`,
   `Source URL: ${row.source.sourceUrl||'Not recorded'}`,
   `Compared entity: ${row.target.id} | ${row.target.type} | ${row.target.label}`,
   `Compared citation: ${row.target.citation||'Not recorded'}`,
   `Compared URL: ${row.target.sourceUrl||'Not recorded'}`,'');}
  const blob=new Blob([lines.join('\n')],{type:'text/plain;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');
  a.href=url;a.download=`atlas-cross-investigation-${new Date().toISOString().slice(0,10)}.txt`;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
 });
 output.append(download);
 const safeSourceLink=(parent,url)=>{if(!url)return;try{const parsed=new URL(url);
  if(!['http:','https:'].includes(parsed.protocol)||parsed.username||parsed.password)return;
  const a=caseE('a','','Open saved source');a.href=parsed.href;a.target='_blank';a.rel='noopener noreferrer';parent.append(a);
 }catch{}};
 for(const match of data.matches){
  const details=caseE('details','atlas-case-compare-match'),title=caseE('summary','',`${match.kind==='handle'?'Review candidate':'Shared identifier'} · ${match.kind}: ${match.canonicalValue}`);
  details.append(title,caseHint(match.matchBasis+'. This is an identifier overlap, not proof of common control or identity.'));
  for(const [caption,item,active] of [['Current investigation',match.source,true],['Compared investigation',match.target,false]]){
   const section=caseE('section','atlas-case-compare-evidence');section.append(caseE('strong','',`${caption}: ${item.label}`),caseE('small','',`${item.type} · Entity ID: ${item.id}`));
   section.append(caseE('small','',`Citation: ${item.citation||'Not recorded'}`));safeSourceLink(section,item.sourceUrl);
   section.append(caseE('small','',`${item.relatedRelationshipCount} related saved relationship(s), showing up to 3:`));
   for(const edge of item.relationshipEvidence){section.append(caseE('small','',`${edge.id} · ${edge.label} · ${edge.confidence} · ${edge.citation||'No citation'}`));safeSourceLink(section,edge.sourceUrl)}
   if(active)section.append(caseButton('Inspect current entity',()=>{caseClose();select('node',item.id)}));
   else section.append(caseButton('Switch & inspect compared entity',async()=>{
    if(!window.confirm('Switch to the compared investigation? Your current investigation will be preserved.'))return;
    try{await settleWrites();caseClose();await activateServerProject(data.targetProject.id);select('node',item.id)}
    catch(err){toast('Unable to open compared entity: '+err.message)}
   }));
   details.append(section);
  }
  output.append(details);
 }
}

// v0.32.1 — immutable, structured executive briefings; no generated assertions.
async function caseBriefings(){
 const pid=activeProjectId,version=serverVersion;
 caseBody.append(caseE('h3','','Intelligence briefing editions'));
 caseBody.append(caseHint('Draft an analyst-authored assessment. Every finding must cite saved investigation evidence. Preview is read-only; issuing freezes a SHA-256-checked edition. A digest detects changes to saved content but does not certify external truth. Issuing requires an individually signed-in editor.'));
 const [catalog,editions,templates,reviews]=await Promise.all([
  api(casePath('/briefings/sources')),api(casePath('/briefings')),api(casePath('/briefings/templates')),
  api(casePath('/briefings/reviews'))]);
 if(pid!==activeProjectId||caseActiveTab!=='briefings'||caseOverlay.hidden)return;
 const form=caseE('section','atlas-case-section');form.append(caseE('h3','','Prepare a new edition'));
 const templatePicker=caseE('select');templatePicker.setAttribute('aria-label','Report template');
 templatePicker.append(new Option('Classic briefing (no structured framework)',''));
 for(const tmpl of templates)templatePicker.append(new Option((tmpl.kind==='case'?'Custom: ':'')+tmpl.name,tmpl.id));
 const templateWrap=caseE('label','atlas-case-field');
 templateWrap.append(caseE('span','','Report template'),templatePicker);
 const templateEditors=caseE('div','atlas-case-briefing-sections');let sectionEntries=[];
 const title=caseField('Briefing title','Investigation assessment — November 2026');title.input.maxLength=140;
 const summary=caseField('Executive summary (analyst-authored)','What the available evidence supports and does not support',true);summary.input.maxLength=4000;
 const limits=caseField('Analytical limitations','Known gaps, possible alternative explanations, and confidence constraints',true);limits.input.maxLength=3000;
 form.append(templateWrap,title.wrap,summary.wrap,limits.wrap,templateEditors);
 const findings=caseE('div','atlas-case-briefing-findings'),entries=[];
 const actions=caseE('div','atlas-case-actions'),previewResult=caseE('section','atlas-case-summary');
 previewResult.hidden=true;
 let lastPreview=null,lastDraftString='',issueKey='',selectedReview=null;
 const issueButton=caseButton('Issue directly (unreviewed)',async()=>{
  if(!lastPreview)return caseMessage('Preview the current draft before issuing');
  const draft=readDraft();
  if(JSON.stringify(draft)!==lastDraftString)return caseMessage('Draft changed; preview again');
  if(!window.confirm('Issue directly without independent review? This creates an immutable, unreviewed edition.'))return;
  issueButton.disabled=true;
  try{
   await settleWrites();
   if(activeProjectId!==pid||serverVersion!==version)throw new Error('Investigation revision changed; preview again');
   const saved=await api(casePath('/briefings/issue'),{method:'POST',body:JSON.stringify({...draft,confirmed:true,previewSha256:lastPreview.sha256,clientRequestId:issueKey})});
   if(pid===activeProjectId&&caseActiveTab==='briefings'){
    await caseRender();caseMessage('Immutable briefing '+saved.id+' issued; digest '+saved.sha256.slice(0,12)+'…');
   }
  }catch(err){caseMessage('Briefing not issued: '+err.message);issueButton.disabled=false}
 },'primary');issueButton.disabled=true;
 function invalidate(){lastPreview=null;lastDraftString='';previewResult.hidden=true;issueButton.disabled=true}
 function renderTemplate(){
  invalidate();sectionEntries=[];templateEditors.replaceChildren();
  const selected=templates.find(t=>t.id===templatePicker.value);
  if(!selected)return;
  templateEditors.append(caseE('h3','','Structured analysis · '+selected.name),caseHint(selected.description));
  for(const part of selected.sections){
   const field=caseField(part.title+(part.required?' (required)':' (optional)'),part.prompt,true);
   field.input.maxLength=4000;field.input.setAttribute('aria-label','Report section: '+part.title);
   field.input.addEventListener('input',invalidate);templateEditors.append(field.wrap);
   sectionEntries.push({key:part.key,input:field.input});
  }
  templateEditors.append(caseHint('All required sections need at least 20 characters. Analyst findings still require supporting saved evidence.'));
 }
 templatePicker.addEventListener('change',renderTemplate);
 function addFinding(){
  if(entries.length>=25){caseMessage('Maximum 25 findings per edition');return}
  invalidate();
  const row=caseE('section','atlas-case-section');
  const statement=caseField('Finding statement (analyst-authored)','A specific observation and qualified interpretation, minimum 20 characters',true);
  statement.input.maxLength=1800;
  const confidence=caseE('select');for(const value of ['low','moderate','high'])confidence.append(new Option(value[0].toUpperCase()+value.slice(1)+' analytical confidence',value));
  const label=caseE('label','atlas-case-field');label.append(caseE('span','','Analytical confidence'),confidence);
  const picker=caseE('select');picker.setAttribute('aria-label','Saved evidence to cite');
  for(const item of catalog)picker.append(new Option(item.kind+': '+item.label.slice(0,90)+' ['+item.ref+']',item.ref));
  const sources=caseE('div','atlas-case-actions'),refs=new Set();
  const sourceList=caseE('div','atlas-case-evidence-list');
  const repaint=()=>{sourceList.replaceChildren();for(const ref of refs){
   const entry=caseE('div','atlas-case-row');entry.append(caseE('small','',ref),caseButton('Remove',()=>{refs.delete(ref);repaint();invalidate()}));sourceList.append(entry);
  }};
  const attach=caseButton('Attach selected source',()=>{
   if(!catalog.length)return caseMessage('Save evidence or a source before creating findings');
   if(refs.size>=8)return caseMessage('Maximum 8 citations per finding');
   refs.add(picker.value);repaint();invalidate();
  });
  sources.append(picker,attach);
  const remove=caseButton('Remove finding',()=>{row.remove();const at=entries.findIndex(x=>x.row===row);if(at>=0)entries.splice(at,1);invalidate()});
  row.append(statement.wrap,label,caseHint('Select a registered source, verified citation, graph record, evidence capture, or promotion journal.'),sources,sourceList,remove);
  findings.append(row);const entry={row,statement,confidence,refs,repaint};entries.push(entry);
  statement.input.addEventListener('input',invalidate);confidence.addEventListener('change',invalidate);
  return entry;
 }
 function readDraft(){return {expectedProjectVersion:version,title:title.input.value.trim(),
  executiveSummary:summary.input.value.trim(),analyticalLimitations:limits.input.value.trim(),
  findings:entries.map(f=>({statement:f.statement.input.value.trim(),confidence:f.confidence.value,sourceRefs:[...f.refs]})),
  ...(templatePicker.value?{templateId:templatePicker.value,
   sections:sectionEntries.map(e=>({key:e.key,body:e.input.value.trim()}))}:{})};}
 title.input.addEventListener('input',invalidate);summary.input.addEventListener('input',invalidate);limits.input.addEventListener('input',invalidate);
 addFinding();form.append(caseE('h3','','Evidence-linked findings'),findings);
 actions.append(caseButton('Add another finding',addFinding),caseButton('Preview current draft',async()=>{
  try{
   await settleWrites();
   if(activeProjectId!==pid||serverVersion!==version)throw new Error('Investigation revision changed; reopen Briefings');
   const draft=readDraft();
   if(!draft.findings.length||draft.findings.some(f=>!f.sourceRefs.length))throw new Error('Attach at least one saved evidence reference to each finding');
   const result=await api(casePath('/briefings/preview'),{method:'POST',body:JSON.stringify(draft)});
   if(pid!==activeProjectId||caseActiveTab!=='briefings'||caseOverlay.hidden)return;
   lastPreview=result;lastDraftString=JSON.stringify(draft);issueKey=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
   previewResult.replaceChildren(caseE('strong','','Read-only preview checked'),
    caseE('small','',`${result.snapshot.findings.length} findings · ${result.sourceCount} distinct sources · graph revision ${version}`),
    caseE('code','atlas-case-digest',result.sha256),
    caseHint('Review all analyst statements and source caveats carefully before issuing. No graph or briefing record was changed.'));
   previewResult.hidden=false;issueButton.disabled=false;caseMessage('Preview ready; evidence fingerprint verified');
  }catch(err){invalidate();caseMessage('Preview failed: '+err.message)}
 },'primary'),issueButton);
 // Review drafting is opt-in: direct issue remains a separately labelled path.
 const saveReviewButton=caseButton('Save for collaborative review',async()=>{
  if(!lastPreview)return caseMessage('Preview this draft before saving it for review');
  const draft=readDraft();
  if(JSON.stringify(draft)!==lastDraftString)return caseMessage('Draft changed; preview again');
  saveReviewButton.disabled=true;
  try{
   await settleWrites();
   if(activeProjectId!==pid||serverVersion!==version)throw Error('Investigation changed; preview again');
   const path=selectedReview?'/briefings/reviews/'+encodeURIComponent(selectedReview.id):'/briefings/reviews';
   const input=selectedReview?{expectedRevision:selectedReview.revision,draft,previewSha256:lastPreview.sha256}:
    {draft,previewSha256:lastPreview.sha256,clientRequestId:issueKey};
   const saved=await api(casePath(path),{method:selectedReview?'PATCH':'POST',body:JSON.stringify(input)});
   if(pid===activeProjectId&&caseActiveTab==='briefings'){
    await caseRender();caseMessage('Collaborative draft saved · revision '+saved.revision+' · '+saved.status);
   }
  }catch(err){saveReviewButton.disabled=false;caseMessage('Collaborative draft not saved: '+err.message)}
 },'primary');
 actions.append(saveReviewButton);
 function loadReviewIntoEditor(data){
  const draft=data.draft;
  selectedReview={id:data.id,revision:data.revision};
  title.input.value=draft.title;summary.input.value=draft.executiveSummary;
  limits.input.value=draft.analyticalLimitations;
  templatePicker.value=draft.templateId||'';renderTemplate();
  for(const section of draft.sections||[]){const target=sectionEntries.find(e=>e.key===section.key);if(target)target.input.value=section.body}
  entries.splice(0).forEach(e=>e.row.remove());
  for(const finding of draft.findings){
   const entry=addFinding();entry.statement.input.value=finding.statement;
   entry.confidence.value=finding.confidence;
   finding.sourceRefs.forEach(ref=>entry.refs.add(ref));entry.repaint();
  }
  invalidate();
  caseMessage('Review draft loaded. Preview again before updating revision '+data.revision+'.');
 }
 form.append(actions,previewResult);caseBody.append(form);
 // Reusable case-specific templates. A saved definition cannot be edited in place.
 const creator=caseE('details','atlas-case-section');creator.append(caseE('summary','','Create a reusable case template'));
 creator.append(caseHint('This stores an immutable framework for this investigation, not a briefing or any evidence. Editors must be individually signed in. Append * to a section title to make it required.'));
 const nameField=caseField('Custom template name','e.g. Regional risk assessment');nameField.input.maxLength=100;
 const descriptionField=caseField('Template purpose','Intended audience, scope and output',true);descriptionField.input.maxLength=500;
 const headingsField=caseField('Section headings (one per line, * = required)','Key judgments*\nRisks and implications*\nFollow-up actions',true);
 headingsField.input.setAttribute('aria-label','Custom template section headings');
 const templateActions=caseE('div','atlas-case-actions');let templateSaveKey='';
 const regenerateKey=()=>{templateSaveKey=''};
 for(const field of [nameField,descriptionField,headingsField])field.input.addEventListener('input',regenerateKey);
 templateActions.append(caseButton('Save reusable template',async()=>{
  try{
   const lines=headingsField.input.value.split(/\r?\n/).map(v=>v.trim()).filter(Boolean);
   if(!lines.length||lines.length>10)throw new Error('Enter between 1 and 10 section headings');
   const used=new Set(),sections=lines.map((line,index)=>{
    const required=line.endsWith('*'),title=(required?line.slice(0,-1):line).trim();
    let key=title.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,34);
    if(!/^[a-z][a-z0-9-]{2,}$/.test(key))key='section-'+(index+1);
    const baseKey=key;let suffix=2;while(used.has(key))key=baseKey.slice(0,35-String(suffix).length)+'-'+suffix++;
    used.add(key);return {key,title,prompt:'Analyst-authored assessment for '+title,required};
   });
   if(!window.confirm('Save this immutable report template for this investigation?'))return;
   if(!templateSaveKey)templateSaveKey=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
   const saved=await api(casePath('/briefings/templates'),{method:'POST',body:JSON.stringify({
    clientRequestId:templateSaveKey,confirmed:true,name:nameField.input.value.trim(),
    description:descriptionField.input.value.trim(),sections})});
   if(pid===activeProjectId&&caseActiveTab==='briefings'){
    await caseRender();caseMessage('Report template '+saved.name+' saved. Select it from the template menu.');
   }
  }catch(err){caseMessage('Template not saved: '+err.message)}
 },'primary'));
 creator.append(nameField.wrap,descriptionField.wrap,headingsField.wrap,templateActions);
 caseBody.append(creator);
 const reviewArea=caseE('section','atlas-case-section');
 reviewArea.append(caseE('h3','','Collaborative drafts and review queue'),
  caseHint('Opt-in two-person review. A separate editor must approve a submitted draft before it can be published. Review notes and decisions are append-only. Issued editions remain immutable.'));
 if(!reviews.length)reviewArea.append(caseHint('No collaborative drafts yet. Preview a report and choose Save for collaborative review.'));
 for(const row of reviews){
  const buttons=[];
  buttons.push(caseButton('Inspect draft and review history',async()=>{
   try{
    const data=await api(casePath('/briefings/reviews/'+encodeURIComponent(row.id)));
    if(activeProjectId!==pid)return;
    const history=caseE('section','atlas-case-section');
    history.append(caseE('h3','','Draft under review: '+data.title),
      caseE('small','',`Owner ${data.ownerId} · state ${data.status} · revision ${data.revision}`),
      caseE('code','atlas-case-digest','Preview SHA-256: '+data.previewSha256),
      caseE('h3','','Executive summary'),caseE('p','',data.draft.executiveSummary),
      caseE('h3','','Analytical limitations'),caseE('p','',data.draft.analyticalLimitations),
      caseE('h3','','Evidence-linked findings'));
    for(const finding of data.draft.findings||[]){
     const entry=caseE('div','atlas-case-row');
     entry.append(caseE('strong','',finding.confidence+' confidence'),
      caseE('p','',finding.statement),caseE('small','','Frozen preview source references: '+finding.sourceRefs.join(', ')));
     history.append(entry);
    }
    if((data.draft.sections||[]).length){
     history.append(caseE('h3','','Structured analysis'));
     for(const section of data.draft.sections){
      const definition=templates.find(t=>t.id===data.draft.templateId)?.sections.find(t=>t.key===section.key);
      if(section.body)history.append(caseE('strong','',definition?.title||section.key),caseE('p','',section.body));
     }
    }
    history.append(caseHint('Review the cited source records separately. The backend revalidates the source and template fingerprint before any approval or publication.'),
      caseE('h3','','Review timeline'));
    for(const event of data.events){
     const entry=caseE('div','atlas-case-row');
     entry.append(caseE('small','',`Revision ${event.revision} · ${event.action} · ${event.actorId} · ${event.createdAt}`));
     if(event.note)entry.append(caseE('p','',event.note));
     history.append(entry);
    }
    reviewArea.append(history);
   }catch(err){caseMessage('Review history unavailable: '+err.message)}
  }));
  if(row.status==='draft'||row.status==='changes_requested')buttons.push(caseButton('Load draft for revision',async()=>{
   try{const data=await api(casePath('/briefings/reviews/'+encodeURIComponent(row.id)));
    if(activeProjectId!==pid)return;loadReviewIntoEditor(data);
   }catch(err){caseMessage('Could not load draft: '+err.message)}
  }));
  async function performReview(action,extra){
   try{
    await settleWrites();
    if(activeProjectId!==pid)return;
    const response=await api(casePath('/briefings/reviews/'+encodeURIComponent(row.id)+'/'+action),{
     method:'POST',body:JSON.stringify({expectedRevision:row.revision,...extra})});
    if(activeProjectId===pid&&caseActiveTab==='briefings'){
     await caseRender();caseMessage('Review updated: '+(response.status||'published')+' · '+(response.editionId||response.id));
    }
   }catch(err){caseMessage('Review action rejected: '+err.message+'; reload to see the latest revision')}
  }
  if(row.status==='draft'||row.status==='changes_requested')buttons.push(caseButton('Submit for independent review',()=>{
   if(window.confirm('Submit this draft to a separate editor for approval?'))performReview('submit',{});
  }));
  if(['draft','submitted','changes_requested'].includes(row.status))buttons.push(caseButton('Add comment',()=>{
   const note=window.prompt('Append a review comment (minimum 5 characters):');
   if(note!==null)performReview('comments',{note:note.trim()});
  }));
  if(row.status==='submitted'){
   buttons.push(caseButton('Approve as independent reviewer',()=>{
    const note=window.prompt('Record independent approval rationale:');
    if(note!==null)performReview('decision',{decision:'approve',note:note.trim()});
   }));
   buttons.push(caseButton('Request changes',()=>{
    const note=window.prompt('Explain the required changes:');
    if(note!==null)performReview('decision',{decision:'request_changes',note:note.trim()});
   }));
  }
  if(row.status==='approved')buttons.push(caseButton('Publish approved edition',()=>{
   if(window.confirm('Publish the independently approved draft as an immutable briefing?'))performReview('publish',{});
  },'primary'));
  const item=caseRow(row.title,`Status ${row.status} · owner ${row.ownerId} · revision ${row.revision} · reviewer ${row.approvedBy||'pending'}`,buttons);
  if(row.editionId)item.append(caseE('small','','Published edition '+row.editionId));
  reviewArea.append(item);
 }
 caseBody.append(reviewArea);
 caseBody.append(caseE('h3','','Previously issued editions'));
 if(!editions.length)caseBody.append(caseHint('No immutable briefings issued in this investigation yet.'));
 for(const row of editions){
  const buttons=[];
  for(const fmt of ['markdown','html'])buttons.push(caseButton('Download '+(fmt==='markdown'?'Markdown':'HTML'),async()=>{
   try{
    const file=await api(casePath('/briefings/'+encodeURIComponent(row.id)+'/export?format='+fmt));
    if(activeProjectId!==pid)return;
    const blob=new Blob([file.content],{type:file.mimeType}),url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download=file.filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
    caseMessage('Downloaded edition '+row.id.slice(0,8)+'… · SHA-256 '+file.sha256.slice(0,12)+'…');
   }catch(err){caseMessage('Download failed: '+err.message)}
  }));
  buttons.push(caseButton('Download PDF',async()=>{
   try{
    const path=casePath('/briefings/'+encodeURIComponent(row.id)+'/export/pdf');
    const resp=await fetch(path,{credentials:'same-origin',headers:{Accept:'application/pdf',
     ...(atlasAccessMode!=='users'&&atlasToken?{Authorization:'Bearer '+atlasToken}:{})}});
    if(!resp.ok){
     if(resp.status===401&&atlasAccessMode==='users'&&/^https?:$/.test(window.location.protocol))window.location.replace('/login');
     throw Error('PDF request failed (HTTP '+resp.status+')');
    }
    if(!(resp.headers.get('content-type')||'').includes('application/pdf'))throw Error('PDF response had an unexpected content type');
    const bytes=new Uint8Array(await resp.arrayBuffer());
    if(bytes.length<8||String.fromCharCode(...bytes.slice(0,5))!=='%PDF-')throw Error('Invalid PDF response');
    if(activeProjectId!==pid)return;
    const digest=resp.headers.get('X-Atlas-Edition-SHA256')||'';
    if(digest!==row.sha256)throw Error('PDF edition fingerprint mismatch');
    const url=URL.createObjectURL(new Blob([bytes],{type:'application/pdf'})),a=document.createElement('a');
    a.href=url;a.download='atlas-briefing-'+row.id+'.pdf';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
    caseMessage('Downloaded PDF edition '+row.id.slice(0,8)+'… · SHA-256 '+digest.slice(0,12)+'…');
   }catch(err){caseMessage('PDF download failed: '+err.message)}
  }));
  const item=caseRow(row.title,`Issued ${row.issuedAt} · ${row.issuedBy} · ${row.templateName||'Classic briefing'} · revision ${row.projectVersion} · ${row.findingCount} findings · ${row.sourceCount} sources`,buttons);
  item.append(caseE('code','atlas-case-digest',row.sha256));caseBody.append(item);
 }
}

async function caseReport(){
 caseBody.append(caseHint('This report is generated from the current saved database revision. It includes entity descriptions, relationship evidence, and registered source records, with explicit evidence limitations.'));
 const report=await api(casePath('/report'));const m=report.summary;
 caseBody.append(caseE('div','atlas-case-summary',`${m.entities} entities · ${m.relationships} relationships · ${m.sourceCoveragePercent}% source coverage · ${m.registeredSources} registered sources`));
 const buttons=caseE('div','atlas-case-actions');
 buttons.append(caseButton('Download printable HTML report',()=>{
  const blob=new Blob([report.html],{type:'text/html;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='atlas-case-report-'+new Date().toISOString().slice(0,10)+'.html';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
 },'primary'));
 buttons.append(caseButton('Preview report',()=>{const blob=new Blob([report.html],{type:'text/html;charset=utf-8'}),url=URL.createObjectURL(blob);window.open(url,'_blank','noopener,noreferrer');setTimeout(()=>URL.revokeObjectURL(url),120000)}));
 buttons.append(caseButton('Export project JSON',()=>$('exportJson').click()));caseBody.append(buttons);
 caseBody.append(caseHint('The HTML report can be printed or saved to PDF from your browser. A source citation does not by itself establish that a claim is true.'));
 await caseStructuredReport();
}
// v0.29.2 — offline-friendly Markdown, plain-text and evidence JSON exports.
// Generated against the saved DB revision; manual edits are never persisted.
async function caseStructuredReport(){
 const pid=activeProjectId,version=serverVersion;
 const area=caseE('section','atlas-case-section atlas-case-export');
 area.append(caseE('h3','','Structured report builder'),caseHint('Create a readable .md or .txt investigation report, or a structured .json evidence snapshot. Saved relationships remain assertions, not verified facts. No model calls or new API keys.'));
 const form=caseE('div','atlas-case-export-grid');
 const selectField=(title,opts)=>{
  const wrap=caseE('label','atlas-case-export-field'),titleEl=caseE('span','',title),el=caseE('select');
  for(const [key,label] of opts)el.append(new Option(label,key));wrap.append(titleEl,el);form.append(wrap);return el;
 };
 const fmt=selectField('File format',[['markdown','Markdown (.md)'],['text','Plain text (.txt)'],['json','Structured evidence (.json)']]);
 const scope=selectField('Report scope',[['all','Entire saved investigation'],['selected',`Only ${opsSelected.size} selected graph entities`]]);
 scope.querySelector('option[value="selected"]').disabled=!opsSelected.size;
 const checks=caseE('div','atlas-case-export-checks');
 const checkbox=(caption,checked)=>{
  const label=caseE('label','atlas-case-export-option'),input=document.createElement('input');input.type='checkbox';input.checked=checked;
  label.append(input,document.createTextNode(caption));checks.append(label);return input;
 };
 const entities=checkbox('Entity register',true),links=checkbox('Relationship evidence register',true);
 const sources=checkbox('Case source register',true),timeline=checkbox('Chronology',true);
 const analysis=checkbox('Analytical observations and research questions',true);
 const redact=checkbox('Remove dedicated source URL fields',false);
 form.append(checks);
 const notes=caseField('Analyst commentary (optional; included in report, not saved to Atlas)','Review notes, caveats, or conclusions for the report reader',true);
 notes.input.maxLength=3000;
 const warning=caseHint('URL redaction does not scrub names, identifiers or links embedded in free-text notes. Review the exported file before sharing.');
 const buttons=caseE('div','atlas-case-actions');
 const generate=caseButton('Generate report preview',async()=>{
  const requestedId=activeProjectId;
  if(requestedId!==pid||serverVersion!==version){caseMessage('Project or revision changed. Reopen Report.');return}
  generate.disabled=true;downloadButton.disabled=true;caseMessage('Generating from saved records…');
  try{
   await settleWrites();
   if(activeProjectId!==pid||serverVersion!==version){caseMessage('Project changed while generating. Reopen Report.');return}
   const options={format:fmt.value,projectVersion:version,
    selectedEntityIds:scope.value==='selected'?[...opsSelected]:[],
    includeEntities:entities.checked,includeRelationships:links.checked,
    includeSources:sources.checked,includeTimeline:timeline.checked,
    includeAnalysis:analysis.checked,redactSourceUrls:redact.checked,
    analystNotes:notes.input.value};
   const result=await api(`/api/projects/${encodeURIComponent(pid)}/reports/structured`,
    {method:'POST',body:JSON.stringify(options)});
   if(activeProjectId!==pid||serverVersion!==version||caseActiveTab!=='report'||caseOverlay.hidden){return}
   latest=result;preview.value=result.content.slice(0,120000);
   const tooLarge=result.content.length>120000;
   preview.readOnly=tooLarge||result.format==='json';
   downloadButton.disabled=false;
   exportNote.textContent=`${result.fileName} · ${result.summary.entities} entities · ${result.summary.relationships} relationships · ${result.summary.registeredSources} sources. `+
    (tooLarge?'Preview shortened to 120,000 characters; download preserves the full report.':
     result.format==='json'?'JSON preview is read-only.':'You can edit the preview before downloading; edits are not saved in Atlas.');
   caseMessage('Report ready. Review the content and download.');
  }catch(err){latest=null;preview.value='';exportNote.textContent='Unable to generate report.';caseMessage('Report failed: '+err.message)}
  finally{generate.disabled=false}
 },'primary');
 const downloadButton=caseButton('Download report',()=>{
  if(!latest||activeProjectId!==pid||serverVersion!==version){caseMessage('Report is stale. Regenerate before downloading.');return}
  const full=latest.content.length>120000;
  const content=latest.format==='json'||full?latest.content:preview.value;
  download(latest.fileName,content,latest.mediaType+';charset=utf-8');
  caseMessage('Report downloaded. Manual changes were not saved in Atlas.');
 });downloadButton.disabled=true;
 let latest=null;
 buttons.append(generate,downloadButton);
 const previewField=caseE('label','atlas-case-export-preview');previewField.append(caseE('span','','Report preview / editable draft'));
 const preview=caseE('textarea');preview.setAttribute('aria-label','Structured report preview');preview.readOnly=true;
 preview.placeholder='Select the format and sections, then generate your report.';
 previewField.append(preview);
 const exportNote=caseHint('No text report has been generated yet.');
 const invalidate=()=>{latest=null;preview.value='';preview.readOnly=true;downloadButton.disabled=true;exportNote.textContent='Options changed; regenerate to preview and download.'};
 for(const element of [fmt,scope,entities,links,sources,timeline,analysis,redact,notes.input])element.addEventListener('input',invalidate);
 area.append(form,notes.wrap,warning,buttons,exportNote,previewField);caseBody.append(area);
}
async function caseDeleteSelected(){
 const ids=[...opsSelected];if(!ids.length){toast('Select nodes first using Shift-click or Select area');return}
 const incident=project.edges.filter(e=>ids.includes(e.source)||ids.includes(e.target)).length;
 if(!window.confirm(`Delete ${ids.length} selected entities and ${incident} associated relationships? Atlas will create a recovery snapshot first.`))return;
 try{await settleWrites();const result=await api(casePath('/nodes/bulk-delete'),{method:'POST',body:JSON.stringify({ids,projectVersion:serverVersion})});
  await activateServerProject(activeProjectId);toast(`Deleted ${result.deletedNodes} nodes and ${result.deletedRelationships} links. Recovery snapshot saved.`);
 }catch(err){toast('Bulk deletion failed: '+err.message+' · Reload if the project has changed')}
}
// Native menu and console integration: adds actions to existing menus.
function caseInsertMenu(menuName,label,handler){const ref=opsMenuRefs.find(x=>x.button.textContent===menuName);if(!ref)return;const el=caseButton(label,()=>{opsCloseMenus();handler()});el.className='atlas-menu-item';el.setAttribute('role','menuitem');ref.popup.append(el)}
caseInsertMenu('Investigation','Manage case…',()=>caseOpen('overview'));
caseInsertMenu('Investigation','Delete investigation…',()=>{caseOpen('overview');void caseDeleteProjectDialog()});
caseInsertMenu('Edit','Delete selected entities…',()=>void caseDeleteSelected());
caseInsertMenu('Tools','Case management…',()=>caseOpen('overview'));
const caseChooser=document.createElement('dialog');
caseChooser.className='atlas-case-chooser';
caseChooser.setAttribute('aria-labelledby','atlasCaseChooserTitle');
const caseChooserTitle=make('h2','');caseChooserTitle.id='atlasCaseChooserTitle';
const caseChooserPicker=make('select','input');caseChooserPicker.setAttribute('aria-label','Available cases');
const caseChooserStatus=make('p','fineprint');caseChooserStatus.setAttribute('role','status');
const caseChooserOpen=make('button','button primary','Open selected case');caseChooserOpen.type='button';
const caseChooserCancel=make('button','button','Cancel');caseChooserCancel.type='button';
const caseChooserActions=make('div','atlas-mon-toolbar');caseChooserActions.append(caseChooserOpen,caseChooserCancel);
caseChooser.append(caseChooserTitle,caseChooserPicker,caseChooserActions,caseChooserStatus);
document.body.append(caseChooser);
caseChooserCancel.onclick=()=>caseChooser.close();
caseChooser.addEventListener('keydown',event=>{if(event.key==='Escape')event.stopPropagation()});
caseChooser.addEventListener('cancel',event=>{if(caseSwitchPending)event.preventDefault()});
caseChooserPicker.onchange=()=>{caseChooserOpen.disabled=caseChooserPicker.value===activeProjectId};
caseChooserOpen.onclick=async()=>{
 caseChooserOpen.disabled=caseChooserCancel.disabled=caseChooserPicker.disabled=true;
 try{if(await switchAtlasCase(caseChooserPicker.value))caseChooser.close()}
 catch(err){caseChooserStatus.textContent=err.message}
 finally{caseChooserCancel.disabled=caseChooserPicker.disabled=false;caseChooserPicker.onchange()}
};
function openCaseChooser(title='Change case'){
 caseChooserTitle.textContent=title;
 caseChooserStatus.textContent='';
 caseChooserPicker.replaceChildren(...[...projectPicker.options].map(option=>new Option(option.textContent,option.value)));
 caseChooserPicker.value=activeProjectId;
 caseChooserOpen.disabled=!caseChooserPicker.options.length||caseChooserPicker.value===activeProjectId;
 if(!caseChooserPicker.options.length)caseChooserStatus.textContent='No saved cases are available.';
 caseChooser.showModal();caseChooserPicker.focus();
}
opsMenu('Case', [['Change case…',()=>openCaseChooser(),''],['Browse cases',()=>openCaseChooser('Browse cases'),''],null,['Manage case',()=>caseOpen('overview'),''],['Snapshots',()=>caseOpen('snapshots'),''],['Collections',()=>caseOpen('collections'),''],['Source register',()=>caseOpen('sources'),''],['Evidence provenance',()=>caseOpen('provenance'),''],['Compare investigations',()=>caseOpen('compare'),''],['Generate report',()=>caseOpen('report'),'']]);
const accountMenu=opsMenu('Account',[
 ['Account security / MFA',()=>{window.location.href='/account'},''],
 ['Sign out',()=>$('atlasLogout').click(),'']
]);
accountMenu.wrap.classList.add('atlas-account-menu');
function syncAccountMenu(){
 const signedIn=atlasAccessMode==='users'&&!!atlasAccessCsrf;
 accountMenu.wrap.hidden=!signedIn;
 accountMenu.button.textContent=signedIn?'Account · '+(atlasAccessName||atlasAccessRole):'Account';
 accountMenu.button.title=accountMenu.button.textContent;
}
syncAccountMenu();
atlasCommands.push({name:'Change case…',help:'Open a saved investigation',action:()=>openCaseChooser()});
const atlasDeleteSelected=caseButton('Delete selected',()=>void caseDeleteSelected(),'danger');
opsControls.append(atlasDeleteSelected);
const caseOldExecute=opsExecute;
opsExecute=async function(raw){const args=opsTokens(String(raw||'').trim());const first=(args[0]||'').toLowerCase();if(first!=='case'&&!(first==='graph'&&args[1]==='delete'))return caseOldExecute(raw);
 opsPrint('atlas > '+raw,'prompt');const sub=(args[1]||'').toLowerCase();
 if(first==='graph'&&sub==='delete'){await caseDeleteSelected();return opsPrint('Deletion requires interactive confirmation and saves a recovery snapshot.','muted')}
 const tabs={open:'overview',snapshots:'snapshots',collections:'collections',sources:'sources',provenance:'provenance',compare:'compare',report:'report'};
 if(sub in tabs){caseOpen(tabs[sub]);return opsPrint('Case management opened: '+sub)}
 if(sub==='delete'){caseOpen('overview');await caseDeleteProjectDialog();return opsPrint('Project deletion requires exact-title confirmation.','muted')}
 return opsPrint('Usage: case open | snapshots | collections | sources | provenance | compare | report | delete | graph delete selected','error');
};
opsCompletions.push('case open','case snapshots','case collections','case sources','case provenance','case compare','case report','case delete','graph delete selected');

// v0.18 / Bounded deterministic graph layouts. Does not modify graph metadata.
const atlasSmartColors={Person:'#65c8dd',Organization:'#a894d9',Domain:'#45d6b5',Website:'#72aaf0',
 'IP Address':'#eab67f',Email:'#e094b9',Phone:'#dcaa77',Username:'#bf94e3',
 Document:'#b8c4d4',Place:'#78bc97',Event:'#e49692',Dataset:'#54b7c6'};
Object.assign(TYPES,atlasSmartColors);
for(const [key,label] of [['mindmap','Mind map (connections)'],['web','Web (force + spacing)'],['community','Connected islands'],['hubs','Hub & bridge network'],['hubs-focus','Hub & bridge (selected anchor)']]){
 const o=new Option(label,key);atlasLayout.append(o)
}
function atlasSmartComponents(nodes,edges){
 const lookup=new Map(nodes.map(n=>[n.id,[]]));
 for(const e of edges)if(lookup.has(e.source)&&lookup.has(e.target)&&e.source!==e.target){lookup.get(e.source).push(e.target);lookup.get(e.target).push(e.source)}
 const groups=[],seen=new Set();for(const node of nodes){if(seen.has(node.id))continue;const comp=[],queue=[node.id];seen.add(node.id);
 for(let i=0;i<queue.length;i++){const id=queue[i];comp.push(id);for(const nb of lookup.get(id)){if(!seen.has(nb)){seen.add(nb);queue.push(nb)}}}
 groups.push(comp)}
 groups.sort((a,b)=>b.length-a.length||a[0].localeCompare(b[0]));return {groups,adj:lookup}
}
// v0.27.2: topology-only hub/bridge layout. Types and claim confidence do not determine membership.
// A hub is a node with substantial *local* connections; a bridge has distinct paths
// toward two hubs. This is a visual organization, never an attribution or entity merge.
function atlasHubBridgePlan(nodes,edges,focusId){
 const positions=new Map(),adj=new Map(nodes.map(n=>[n.id,new Set()]));
 for(const edge of edges){if(edge.source===edge.target||!adj.has(edge.source)||!adj.has(edge.target))continue;
  adj.get(edge.source).add(edge.target);adj.get(edge.target).add(edge.source)}
 const neighbors=new Map([...adj].map(([id,links])=>[id,[...links].sort()]));
 const components=[],visited=new Set();
 for(const id of [...neighbors.keys()].sort()){
  if(visited.has(id))continue;const group=[],queue=[id];visited.add(id);
  for(let i=0;i<queue.length;i++){const current=queue[i];group.push(current);
   for(const other of neighbors.get(current))if(!visited.has(other)){visited.add(other);queue.push(other)}}
  components.push(group.sort());
 }
 components.sort((a,b)=>b.length-a.length||a[0].localeCompare(b[0]));
 const distances=(start)=>{const dist=new Map([[start,0]]),queue=[start];
  for(let i=0;i<queue.length;i++){const id=queue[i],d=dist.get(id)+1;
   for(const other of neighbors.get(id))if(!dist.has(other)){dist.set(other,d);queue.push(other)}}
  return dist;
 };
 let cursorX=0,cursorY=0,rowHeight=0;
 const rowLimit=Math.max(5000,Math.min(27000,Math.sqrt(nodes.length)*550)),padding=270;
 for(const component of components){
  const degree=new Map(component.map(id=>[id,neighbors.get(id).length]));
  const peripheral=new Map(component.map(id=>[id,neighbors.get(id).filter(nb=>neighbors.get(nb).length<=2).length]));
  const score=id=>degree.get(id)+peripheral.get(id)*2.4;
  const candidates=[...component].sort((a,b)=>score(b)-score(a)||a.localeCompare(b));
  const cap=Math.min(9,Math.max(1,Math.ceil(component.length/7))),strongest=score(candidates[0]);
  const hubs=[],hubDistances=new Map();
  const addHub=id=>{hubs.push(id);hubDistances.set(id,distances(id))};
  if(focusId&&degree.has(focusId))addHub(focusId);
  for(const id of candidates){
   if(hubs.includes(id)||hubs.length>=cap)break;
   if(hubs.length&& (degree.get(id)<3||score(id)<Math.max(4,strongest*.33)))continue;
   const independent=hubs.every(hub=>{
    const distance=hubDistances.get(hub).get(id);
    if(distance>=3)return true;
    // Adjacent hubs can still head separate star-shaped neighborhoods.
    const overlap=neighbors.get(id).filter(nb=>adj.get(hub).has(nb)).length;
    const overlapRatio=overlap/Math.max(1,Math.min(degree.get(id),degree.get(hub)));
    return (peripheral.get(id)>=2&&peripheral.get(hub)>=2&&overlapRatio<.35)||
           (hub===focusId&&peripheral.get(id)>=2);
   });
   if(independent)addHub(id);
  }
  if(!hubs.length)addHub(candidates[0]);
  const memberGroups=new Map(hubs.map(id=>[id,[]])),bridges=[];
  for(const id of component){
   if(memberGroups.has(id))continue;
   const near=hubs.map(hub=>({hub,d:hubDistances.get(hub).get(id)}))
    .sort((a,b)=>a.d-b.d||a.hub.localeCompare(b.hub));
   const first=near[0],second=near[1];
   // Require separate *neighboring paths* toward each hub, not merely near distances.
   const viaFirst=neighbors.get(id).filter(nb=>hubDistances.get(first.hub).get(nb)<first.d);
   const viaSecond=second?neighbors.get(id).filter(nb=>hubDistances.get(second.hub).get(nb)<second.d):[];
   const crossPaths=viaFirst.some(a=>viaSecond.some(b=>a!==b));
   if(second&&degree.get(id)>=2&&second.d-first.d<=2&&crossPaths){bridges.push({id,near});continue}
   memberGroups.get(first.hub).push(id);
  }
  const radii=new Map(hubs.map(id=>[id,205+145*Math.sqrt(memberGroups.get(id).length)]));
  // Place independently owned neighborhoods around their structural hubs.
  // Closely connected hubs are adjacent in the outer ring where possible.
  const order=[hubs[0]],unused=new Set(hubs.slice(1));
  while(unused.size){const last=order[order.length-1];
   const next=[...unused].sort((a,b)=>hubDistances.get(last).get(a)-hubDistances.get(last).get(b)||a.localeCompare(b))[0];
   order.push(next);unused.delete(next)}
  const centers=new Map();
  if(order.length===1)centers.set(order[0],{x:0,y:0});
  else if(order.length===2){const d=radii.get(order[0])+radii.get(order[1])+780;
   centers.set(order[0],{x:-d/2,y:0});centers.set(order[1],{x:d/2,y:0})}
  else{
   const m=order.length,maximumGap=Math.max(...order.map((id,i)=>radii.get(id)+radii.get(order[(i+1)%m])+680));
   const radius=Math.max(780,maximumGap/(2*Math.sin(Math.PI/m)));
   order.forEach((id,i)=>{const angle=2*Math.PI*i/m-Math.PI/2;
    centers.set(id,{x:radius*Math.cos(angle),y:radius*Math.sin(angle)})});
  }
  for(const hub of hubs){const center=centers.get(hub);positions.set(hub,{...center});
   const members=memberGroups.get(hub).sort((a,b)=>degree.get(b)-degree.get(a)||a.localeCompare(b));
   members.forEach((id,i)=>{const angle=(i+1)*2.399963229728653,rad=180+128*Math.sqrt(i);
    positions.set(id,{x:center.x+rad*Math.cos(angle),y:center.y+rad*Math.sin(angle)})});
  }
  bridges.sort((a,b)=>a.id.localeCompare(b.id));
  bridges.forEach(({id,near},i)=>{
   const first=near[0],second=near[1],a=centers.get(first.hub),b=centers.get(second.hub);
   const t=first.d/(first.d+second.d),dx=b.x-a.x,dy=b.y-a.y,len=Math.max(1,Math.hypot(dx,dy));
   const stagger=(i%2===0?1:-1)*(45+Math.floor(i/2)%4*36);
   positions.set(id,{x:a.x+dx*t-dy/len*stagger,y:a.y+dy*t+dx/len*stagger});
  });
  let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
  for(const id of component){const pt=positions.get(id);
   minX=Math.min(minX,pt.x);maxX=Math.max(maxX,pt.x);minY=Math.min(minY,pt.y);maxY=Math.max(maxY,pt.y)}
  const width=maxX-minX+padding*2,height=maxY-minY+padding*2;
  if(cursorX>0&&cursorX+width>rowLimit){cursorX=0;cursorY+=rowHeight;rowHeight=0}
  for(const id of component){const pt=positions.get(id);pt.x+=cursorX+padding-minX;pt.y+=cursorY+padding-minY}
  cursorX+=width;rowHeight=Math.max(rowHeight,height);
 }
 return positions;
}
function atlasSmartPlan(nodes,edges,mode,focusId){
 if(mode==='hubs')return atlasSmartFinalizePositions(nodes,atlasHubBridgePlan(nodes,edges,focusId));
 const result=new Map(),degree=new Map(nodes.map(n=>[n.id,0]));
 for(const e of edges){if(degree.has(e.source)&&degree.has(e.target)){degree.set(e.source,degree.get(e.source)+1);degree.set(e.target,degree.get(e.target)+1)}}
 const {groups,adj}=atlasSmartComponents(nodes,edges);
 const lookup=new Map(nodes.map(n=>[n.id,n]));
 let offset=0;
 if(mode==='mindmap'){
  for(const comp of groups){const root=[...comp].sort((a,b)=>degree.get(b)-degree.get(a)||a.localeCompare(b))[0];
   const depth=new Map([[root,0]]),queue=[root];
   for(let i=0;i<queue.length;i++){for(const nb of adj.get(queue[i]))if(!depth.has(nb)){depth.set(nb,depth.get(queue[i])+1);queue.push(nb)}}
   const rows=new Map();for(const id of comp){const d=depth.get(id)||0;if(!rows.has(d))rows.set(d,[]);rows.get(d).push(id)}
   const maxWidth=Math.max(...[...rows.values()].map(r=>Math.max(1,r.length)*215),215);
   for(const [level,row] of rows){row.sort((a,b)=>degree.get(b)-degree.get(a)||a.localeCompare(b));
    for(let j=0;j<row.length;j++)result.set(row[j],{x:offset+maxWidth/2+(j-(row.length-1)/2)*215,y:level*155})}
   offset+=maxWidth+330;
  }
 }else{
  // Connected islands begin in compact, independent blocks.
  let cursorX=0;
  for(const comp of groups){const size=Math.max(240,Math.ceil(Math.sqrt(comp.length))*206);
   comp.forEach((id,i)=>{const theta=i*2.399963229728653;const radius=Math.sqrt(i)*120;result.set(id,{x:cursorX+size/2+radius*Math.cos(theta),y:size/2+radius*Math.sin(theta)})});
   cursorX+=size+260;
  }
  if(mode==='web'){
   const ids=nodes.map(n=>n.id),index=new Map(ids.map((id,i)=>[id,i]));const p=ids.map(id=>result.get(id));
   const vx=new Float64Array(ids.length),vy=new Float64Array(ids.length);
   const links=edges.map(e=>[index.get(e.source),index.get(e.target)]).filter(([a,b])=>a!==undefined&&b!==undefined&&a!==b);
   const rounds=nodes.length>900?65:nodes.length>350?90:115,cell=260;
   for(let t=0;t<rounds;t++){
    const fx=new Float64Array(ids.length),fy=new Float64Array(ids.length),bins=new Map();
    for(let i=0;i<p.length;i++){const key=`${Math.floor(p[i].x/cell)}:${Math.floor(p[i].y/cell)}`;if(!bins.has(key))bins.set(key,[]);bins.get(key).push(i)}
    for(let i=0;i<p.length;i++){
     const cx=Math.floor(p[i].x/cell),cy=Math.floor(p[i].y/cell);
     for(let x=cx-1;x<=cx+1;x++)for(let y=cy-1;y<=cy+1;y++)for(const j of bins.get(`${x}:${y}`)||[]){if(j<=i)continue;
      let dx=p[i].x-p[j].x,dy=p[i].y-p[j].y;let d2=dx*dx+dy*dy;
      if(d2>cell*cell*2)continue;if(d2<1){dx=1+(i%5)*2;dy=1+(j%7)*2;d2=dx*dx+dy*dy}
      const d=Math.sqrt(d2),m=Math.min(25,85000/d2);fx[i]+=dx/d*m;fy[i]+=dy/d*m;fx[j]-=dx/d*m;fy[j]-=dy/d*m;
     }
    }
    for(const [i,j] of links){const dx=p[j].x-p[i].x,dy=p[j].y-p[i].y,d=Math.max(1,Math.hypot(dx,dy));
     const f=Math.max(-8,Math.min(8,(d-230)*.013));fx[i]+=dx/d*f;fy[i]+=dy/d*f;fx[j]-=dx/d*f;fy[j]-=dy/d*f}
    const temperature=1-t/rounds;
    for(let i=0;i<p.length;i++){
     vx[i]=(vx[i]+fx[i])*.77;vy[i]=(vy[i]+fy[i])*.77;
     p[i].x+=Math.max(-35,Math.min(35,vx[i]))*(.4+temperature*.6);
     p[i].y+=Math.max(-35,Math.min(35,vy[i]))*(.4+temperature*.6);
    }
   }
  }
 }
 return atlasSmartFinalizePositions(nodes,result);
}
function atlasSmartFinalizePositions(nodes,result){
 // Spatial-binned ellipse separation: larger horizontal spacing protects labels.
 const ids=nodes.map(n=>n.id),cell=260;
 for(let pass=0;pass<14;pass++){
  let changed=false;const bins=new Map();for(const id of ids){const p=result.get(id);const key=`${Math.floor(p.x/cell)}:${Math.floor(p.y/cell)}`;if(!bins.has(key))bins.set(key,[]);bins.get(key).push(id)}
  for(const id of ids){const p=result.get(id),cx=Math.floor(p.x/cell),cy=Math.floor(p.y/cell);
   for(let a=cx-1;a<=cx+1;a++)for(let b=cy-1;b<=cy+1;b++)for(const other of bins.get(`${a}:${b}`)||[]){if(id>=other)continue;const q=result.get(other);
    const dx=p.x-q.x,dy=p.y-q.y,norm=Math.sqrt((dx/175)**2+(dy/122)**2);
    if(norm>=1)continue;const theta=norm<.001?(id.charCodeAt(0)%5)*.8:Math.atan2(dy/122,dx/175);
    const amount=(1-norm)*.52;p.x+=Math.cos(theta)*175*amount;p.y+=Math.sin(theta)*122*amount;q.x-=Math.cos(theta)*175*amount;q.y-=Math.sin(theta)*122*amount;changed=true;
   }
  }if(!changed)break;
 }
 let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
 for(const p of result.values()){minX=Math.min(minX,p.x);maxX=Math.max(maxX,p.x);minY=Math.min(minY,p.y);maxY=Math.max(maxY,p.y)}
 const centerX=(minX+maxX)/2,centerY=(minY+maxY)/2;
 for(const p of result.values()){p.x=Math.max(-45000,Math.min(45000,p.x-centerX));p.y=Math.max(-45000,Math.min(45000,p.y-centerY))}
 return result;
}
const atlasPreviousArrange=atlasArrange;
atlasArrange=function(mode){if(!['web','mindmap','community','hubs','hubs-focus'].includes(mode))return atlasPreviousArrange(mode);
 if(!project.nodes.length)return;
 if(project.nodes.length>1500){toast('Smart layouts support up to 1,500 entities');return}
 if(mode==='hubs-focus'&&!(selected?.kind==='node'&&project.nodes.some(n=>n.id===selected.id))){toast('Select a graph entity to use as the hub anchor');return}
 const before=new Map(project.nodes.map(n=>[n.id,{x:n.x,y:n.y}]));
 const planned=atlasSmartPlan(project.nodes,project.edges,mode==='hubs-focus'?'hubs':mode,mode==='hubs-focus'?selected.id:null);
 for(const n of project.nodes){const p=planned.get(n.id);if(p){n.x=p.x;n.y=p.y}}
 opsSaveMove(before);fit();toast((mode==='web'?'Web':mode==='mindmap'?'Mind map':mode==='community'?'Connected islands':'Hub & bridge')+' layout saved. Use Undo to restore previous positions.');
};
const smartGraphMenu=opsMenuRefs.find(x=>x.button.textContent==='Graph');
if(smartGraphMenu)for(const [mode,label] of [['web','Web: force + overlap reduction'],['mindmap','Mind map: connections'],['community','Connected islands'],['hubs','Hub & bridge network'],['hubs-focus','Hub & bridge: selected anchor']]){
 const b=document.createElement('button');b.type='button';b.className='atlas-menu-item';b.textContent=label;b.onclick=()=>{opsCloseMenus();if(confirm(`Apply ${label} layout? Changes can be undone.`))atlasArrange(mode)};smartGraphMenu.popup.append(b)
}
const smartPrevExecute=opsExecute;
opsExecute=async function(raw){const args=opsTokens(String(raw||'').trim());if(args[0]==='graph'&&args[1]==='layout'&&['web','mindmap','community','hubs'].includes(args[2])&&args.length===3){
 opsPrint('atlas > '+raw,'prompt');atlasArrange(args[2]);return opsPrint(`Applied ${args[2]} layout.`, 'success')}
 if(args[0]==='graph'&&args[1]==='layout'&&args[2]==='hubs'&&args[3]==='focus'&&args.length===4){
  if(selected?.kind!=='node')return opsPrint('Select an entity first: entity focus <id/name>', 'error');
  opsPrint('atlas > '+raw,'prompt');atlasArrange('hubs-focus');return opsPrint('Applied hub & bridge layout with selected anchor.', 'success')}
 return smartPrevExecute(raw)};
opsCompletions.push('graph layout mindmap','graph layout web','graph layout community','graph layout hubs','graph layout hubs focus');

// v0.18 — reviewed dataset ingestion, bounded file sizes, no executable plugins.
const integrationOverlay=document.createElement('div');integrationOverlay.className='atlas-integration-overlay';integrationOverlay.id='atlasIntegrationOverlay';integrationOverlay.hidden=true;
integrationOverlay.innerHTML=`<section class="atlas-integration-dialog" role="dialog" aria-modal="true" aria-label="Dataset integration">
<header><div><h2>Data integration</h2><p>Import local CSV or GraphML files. Review before modifying the graph.</p></div><button type="button" id="integrationClose" aria-label="Close">×</button></header>
<nav class="atlas-integration-tabs"><button type="button" data-tab="import" class="active">Import dataset</button><button type="button" data-tab="providers">Connectors & providers</button></nav>
<div class="atlas-integration-body" id="integrationBody"></div><footer id="integrationStatus" role="status">No data has been imported.</footer></section>`;
document.body.append(integrationOverlay);
const integrationBody=integrationOverlay.querySelector('#integrationBody');
const integrationStatus=integrationOverlay.querySelector('#integrationStatus');
const integrationClose=()=>integrationOverlay.hidden=true;
integrationOverlay.querySelector('#integrationClose').onclick=integrationClose;
integrationOverlay.addEventListener('pointerdown',e=>{if(e.target===integrationOverlay)integrationClose()});
let integrationFiles={nodesCsv:'',edgesCsv:'',graphml:''},integrationPreview=null,integrationFormat='csv';
let integrationMapping={},integrationTab='import';
function integrationEl(tag,cls,text){const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el}
function integrationNote(t,kind=''){integrationStatus.textContent=t;integrationStatus.dataset.kind=kind}
function integrationButton(label,fn,cls=''){const btn=integrationEl('button','atlas-integration-btn '+cls,label);btn.type='button';btn.onclick=fn;return btn}
function integrationField(label,accept,callback){const wrap=integrationEl('label','atlas-integration-file');wrap.append(integrationEl('span','',label));const input=document.createElement('input');input.type='file';input.accept=accept;input.onchange=async()=>{const file=input.files?.[0];if(!file)return;if(file.size>500000){integrationNote('Maximum file size is 500 KB.','error');return}callback(await file.text());integrationPreview=null;integrationNote('File loaded: '+file.name)};wrap.append(input);return wrap}
function integrationCurrentPayload(){return {format:integrationFormat,...integrationFiles,mapping:integrationMapping}}
function integrationRenderMapping(){
 const container=document.getElementById('integrationMapping');if(!container)return;container.replaceChildren();
 if(integrationFormat!=='csv')return;
 const header=(integrationFiles.nodesCsv.split(/\r?\n/)[0]||'').replace(/^\uFEFF/,'');const values=header.split(',').map(x=>x.replace(/^"|"$/g,'').trim()).filter(Boolean).slice(0,80);
 if(!values.length)return;
 container.append(integrationEl('h3','','Column mapping (nodes CSV)'));
 for(const key of ['id','label','type','citation','url','externalId']){
  const label=integrationEl('label','atlas-integration-map');label.append(integrationEl('span','',key));const sel=document.createElement('select');
  const opts=['',...values];for(const val of opts){const op=document.createElement('option');op.value=val;op.textContent=val||'Auto / not provided';sel.append(op)}
  sel.value=integrationMapping[key]||((values.find(v=>v.toLowerCase()===key.toLowerCase()))||'');
  sel.onchange=()=>{if(sel.value)integrationMapping[key]=sel.value;else delete integrationMapping[key];integrationPreview=null};label.append(sel);container.append(label);
 }
 container.append(integrationEl('p','atlas-integration-hint','For relationship CSV, use source, target, label, confidence, citation and url columns. IDs should reference node IDs, not display names.'));
}
function integrationRenderForm(){integrationBody.replaceChildren();integrationNote('Changes are not saved until you approve the findings.');
 const toolbar=integrationEl('div','atlas-integration-toolbar');const mode=integrationEl('label','');mode.append(integrationEl('span','','Format '));const format=document.createElement('select');for(const f of ['csv','graphml']){const o=new Option(f==='csv'?'CSV (entities + relationships)':'GraphML network',f);format.append(o)}format.value=integrationFormat;format.onchange=()=>{integrationFormat=format.value;integrationPreview=null;integrationRenderForm()};mode.append(format);toolbar.append(mode);integrationBody.append(toolbar);
 const files=integrationEl('div','atlas-integration-files');
 if(integrationFormat==='csv'){
  files.append(integrationField('Entities CSV', '.csv,text/csv',text=>{integrationFiles.nodesCsv=text;integrationRenderMapping()}));
  files.append(integrationField('Relationships CSV (optional)', '.csv,text/csv',text=>{integrationFiles.edgesCsv=text}));
 }else files.append(integrationField('GraphML network (.graphml)', '.graphml,.xml,text/xml',text=>{integrationFiles.graphml=text}));
 integrationBody.append(files);
 const map=integrationEl('div','atlas-integration-mapping');map.id='integrationMapping';integrationBody.append(map);integrationRenderMapping();
 const actions=integrationEl('div','atlas-integration-actions');actions.append(integrationButton('Preview import',()=>void integrationLoadPreview(),'primary'));
 actions.append(integrationButton('Download CSV templates',()=>integrationDownloadTemplates()));integrationBody.append(actions);
 integrationBody.append(integrationEl('div','atlas-integration-preview','Choose files to review a bounded, source-aware import.'));
}
function integrationDownloadTemplates(){
 const files={'atlas-nodes.csv':'id,type,label,citation,url,description\norg1,Organization,Example Organization,,https://example.org,Research example\ndom1,Domain,example.org,,https://example.org,\n',
 'atlas-edges.csv':'id,source,target,label,confidence,citation,url\nlink1,org1,dom1,operates,Unverified,,\n'};
 for(const [name,body] of Object.entries(files)){const url=URL.createObjectURL(new Blob([body],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
}
async function integrationLoadPreview(){if(!activeProjectId){integrationNote('Open an investigation first.','error');return}
 integrationNote('Validating import…');try{await settleWrites();const r=await api(`/api/projects/${encodeURIComponent(activeProjectId)}/imports/preview`,{method:'POST',body:JSON.stringify(integrationCurrentPayload())});integrationPreview=r;integrationRenderPreview(r)}catch(err){integrationNote('Preview failed: '+err.message,'error')}
}
function integrationRenderPreview(r){const root=integrationBody.querySelector('.atlas-integration-preview');root.replaceChildren();
 root.append(integrationEl('h3','',`Review · ${r.summary.newNodes} new entities · ${r.summary.newEdges} new relationships`));
 root.append(integrationEl('p','atlas-integration-hint',`Existing entities and exact duplicate relationships are reused or skipped. ${r.issues.length} validation notice(s). Select the findings you want to import.`));
 if(r.issues.length){const details=integrationEl('details','');details.append(integrationEl('summary','',`Review ${r.issues.length} validation notices`));for(const issue of r.issues.slice(0,80))details.append(integrationEl('p','atlas-integration-issue',issue));root.append(details)}
 const list=integrationEl('div','atlas-integration-review');const names=new Map(r.nodes.map(n=>[n.id,n.label]));
 function group(title,items,kind){const section=integrationEl('section','');section.append(integrationEl('h4','',`${title} (${items.length})`));const bulk=integrationButton('Select all new',()=>{for(const ch of section.querySelectorAll('input[type=checkbox]:not(:disabled)'))ch.checked=true});section.append(bulk);
  for(const item of items){const label=integrationEl('label','atlas-integration-choice');const cb=document.createElement('input');cb.type='checkbox';cb.dataset.kind=kind;cb.value=item.sourceKey;cb.checked=item.status==='new';cb.disabled=item.status==='existing';label.append(cb);label.append(integrationEl('span','',kind==='node'?`${item.label} · ${item.type}`:`${item.label} · ${names.get(item.source)||item.source} → ${names.get(item.target)||item.target}`));label.append(integrationEl('small','',item.status));section.append(label)}
  list.append(section)}
 group('Entities',r.nodes,'node');group('Relationships',r.edges,'edge');root.append(list);
 const actions=integrationEl('div','atlas-integration-actions');actions.append(integrationButton('Import selected into investigation',()=>void integrationCommit(),'primary'));actions.append(integrationButton('Cancel',integrationClose));root.append(actions);integrationNote('Preview ready. No database changes have been made.')
}
async function integrationCommit(){if(!integrationPreview)return;const r=integrationPreview;
 const checked=kind=>[...integrationBody.querySelectorAll(`input[data-kind="${kind}"]:checked`)].map(x=>x.value);
 const nodeKeys=checked('node'),edgeKeys=checked('edge');if(!nodeKeys.length&&!edgeKeys.length){integrationNote('Select at least one new finding.','error');return}
 if(!window.confirm(`Import ${nodeKeys.length} selected entities and ${edgeKeys.length} selected relationships? Only approved findings will be written.`))return;
 integrationNote('Importing approved findings…');try{
  const result=await api(`/api/projects/${encodeURIComponent(activeProjectId)}/imports/commit`,{method:'POST',body:JSON.stringify({...integrationCurrentPayload(),fingerprint:r.fingerprint,projectVersion:r.projectVersion,nodeKeys,edgeKeys})});
  await activateServerProject(activeProjectId);integrationPreview=null;integrationClose();toast(`Imported ${result.addedNodes} entities and ${result.addedEdges} relationships.`);
  if(result.addedNodes>1&&window.confirm('Arrange the network with Web layout now? This will reposition graph nodes; Undo can restore their previous positions.'))atlasArrange('web')
 }catch(err){integrationNote('Import blocked: '+err.message+' · Preview again if the project changed.','error')}
}
async function integrationRenderProviders(){integrationBody.replaceChildren(integrationEl('p','atlas-integration-hint','Provider configuration is server-side; API secrets are never stored in the browser. File connectors are enabled by default.'));
 try{const response=await api('/api/connectors');const list=integrationEl('div','atlas-integration-provider-list');for(const p of response.connectors){const row=integrationEl('div','atlas-integration-provider');row.append(integrationEl('strong','',p.name),integrationEl('span','',p.description),integrationEl('small','',p.enabled?'Available':'Disabled by server configuration'));list.append(row)}integrationBody.append(list)}catch(err){integrationNote('Cannot load connector registry: '+err.message,'error')}
}
function integrationOpen(tab='import'){integrationTab=tab;integrationOverlay.hidden=false;for(const b of integrationOverlay.querySelectorAll('[data-tab]'))b.classList.toggle('active',b.dataset.tab===tab);if(tab==='providers')void integrationRenderProviders();else integrationRenderForm()}
for(const b of integrationOverlay.querySelectorAll('[data-tab]'))b.onclick=()=>integrationOpen(b.dataset.tab);
opsMenu('Data', [['Import CSV / GraphML…',()=>integrationOpen('import'),''],['Connectors & providers…',()=>integrationOpen('providers'),'']]);
const invRef=opsMenuRefs.find(x=>x.button.textContent==='Investigation');if(invRef){const b=integrationButton('Import research dataset…',()=>{opsCloseMenus();integrationOpen('import')});b.className='atlas-menu-item';invRef.popup.append(b)}
const integrationPrevExecute=opsExecute;
opsExecute=async function(raw){const args=opsTokens(String(raw||'').trim());if(args[0]?.toLowerCase()==='data'){opsPrint('atlas > '+raw,'prompt');if(args[1]==='import'){integrationOpen('import');return opsPrint('Opened dataset import panel.');}if(args[1]==='providers'){integrationOpen('providers');return opsPrint('Opened connector registry.')}return opsPrint('Usage: data import | data providers','error')}return integrationPrevExecute(raw)};
opsCompletions.push('data import','data providers');
// The v0.15 graph intelligence layer sets an older caption during initialization.
// Always set the current release label last in the reproducible frontend pipeline.
if(typeof opsBrandCaption!=='undefined'&&opsBrandCaption)opsBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · __ATLAS_VERSION__';

const atlasWorldPaths=["M717.2,213.3 720.0,213.1 717.5,214.0 717.2,213.3Z","M715.3,214.8 717.1,216.3 714.8,216.3 715.3,214.8Z","M427.8,181.9 438.4,189.4 439.0,201.8 429.1,203.0 419.2,193.0 420.8,182.3 427.8,181.9Z","M342.7,124.7 342.6,128.2 336.1,128.1 334.1,137.3 325.9,138.0 330.5,137.0 337.2,126.2 342.7,124.7Z","M114.3,82.0 105.1,78.3 99.0,71.4 100.0,68.2 89.0,60.4 85.1,62.2 78.0,59.4 78.0,40.6 87.0,42.2 103.7,39.0 133.0,44.6 142.2,45.2 147.7,42.4 157.1,44.7 164.7,42.8 167.7,45.4 171.5,41.9 167.1,39.8 169.6,36.2 185.3,45.6 189.0,40.2 194.8,40.7 197.4,41.7 197.2,45.8 188.5,46.9 178.6,52.8 171.5,58.2 170.6,62.1 175.4,65.8 195.5,69.7 200.2,77.6 202.8,74.9 200.3,70.7 206.9,66.9 203.0,62.4 205.3,60.3 203.8,55.4 212.3,55.1 220.8,57.9 221.4,62.1 224.7,63.6 230.8,59.3 236.4,67.3 245.3,70.7 248.6,75.7 239.9,79.5 227.2,79.5 217.8,86.4 229.9,81.5 231.1,87.5 237.0,88.2 239.0,86.0 240.4,88.2 229.3,92.9 227.7,91.1 231.1,89.4 225.7,89.7 221.5,85.1 217.0,90.0 210.3,90.0 195.1,96.6 194.9,89.3 183.2,83.4 170.4,81.2 114.3,82.0Z","M193.9,55.7 193.5,54.2 196.2,54.2 193.9,55.7Z","M203.2,34.2 198.3,32.6 207.5,34.3 203.2,34.2Z","M200.7,56.7 200.1,55.2 201.5,55.7 200.7,56.7Z","M170.3,28.7 171.7,30.8 166.4,30.1 170.3,28.7Z","M171.2,24.4 167.7,24.9 167.1,24.3 171.2,24.4Z","M165.3,22.3 168.9,23.2 162.7,22.3 165.3,22.3Z","M200.3,30.2 175.2,30.3 165.8,26.5 200.3,30.2Z","M134.6,23.9 140.3,24.0 132.9,24.5 134.6,23.9Z","M137.0,22.3 140.7,22.8 134.9,23.2 137.0,22.3Z","M248.8,77.4 246.4,80.4 253.0,81.5 253.9,86.7 251.5,84.5 241.5,84.8 248.8,77.4Z","M188.2,48.5 196.9,52.0 199.8,52.5 185.6,52.9 188.2,48.5Z","M198.5,35.9 222.4,38.9 226.1,41.6 222.4,42.6 236.3,46.3 232.2,50.0 224.0,47.5 230.7,53.2 222.4,52.5 227.7,56.1 222.2,55.3 210.3,50.6 202.9,50.9 212.1,49.1 213.4,43.9 202.1,39.7 182.6,39.2 179.6,35.5 188.3,32.4 188.5,34.9 195.4,32.5 198.5,35.9Z","M168.0,33.1 175.2,31.8 179.0,32.3 169.2,35.9 168.0,33.1Z","M114.3,27.8 121.8,25.0 127.6,24.7 125.8,26.9 114.3,27.8Z","M93.9,73.2 96.5,71.8 97.6,75.6 93.9,73.2Z","M149.0,21.4 158.3,22.4 160.7,24.2 149.6,23.2 151.6,22.6 149.0,21.4Z","M113.0,83.0 108.7,82.3 103.3,78.5 108.5,79.4 113.0,83.0Z","M110.2,31.4 124.9,31.6 129.0,33.0 113.8,38.2 108.1,36.3 112.1,32.6 110.2,31.4Z","M129.2,27.0 148.6,29.0 135.6,31.2 124.6,29.6 129.2,27.0Z","M143.2,33.8 157.8,40.8 133.4,42.9 125.3,40.1 135.2,39.3 121.2,36.9 129.6,33.4 143.6,36.7 143.2,33.8Z","M159.1,34.6 156.9,33.3 165.2,32.5 163.9,34.0 166.9,34.9 163.3,37.5 155.0,35.0 159.1,34.6Z","M146.8,32.8 149.5,32.7 151.0,33.2 149.2,34.5 146.8,32.8Z","M163.0,26.6 163.7,30.0 155.0,28.9 154.9,27.3 163.0,26.6Z","M168.0,18.8 175.2,17.5 188.4,21.3 174.2,23.3 168.0,18.8Z","M176.8,16.2 201.4,13.7 236.3,14.7 206.2,21.4 209.2,22.9 198.9,27.6 181.0,27.1 183.5,24.2 190.0,24.9 184.1,23.3 189.8,21.3 186.1,19.5 196.3,19.1 176.8,16.2Z","M209.6,45.1 206.0,45.8 205.5,44.8 208.2,43.4 209.6,45.1Z","M163.6,39.7 167.5,42.5 160.4,41.2 163.6,39.7Z","M231.0,80.3 234.3,80.6 236.4,81.8 232.8,81.2 231.0,80.3Z","M231.7,87.2 232.7,86.9 236.0,87.1 234.3,88.1 231.7,87.2Z","M114.3,82.0 170.4,81.2 183.2,83.4 194.9,89.3 194.6,96.6 210.3,90.0 217.0,90.0 221.5,85.1 226.1,90.4 219.8,92.6 220.1,96.7 208.9,101.0 209.9,103.2 208.1,105.6 207.3,101.7 206.0,103.5 208.5,108.9 197.3,117.1 199.2,129.6 192.6,120.1 187.2,119.2 180.8,119.7 181.2,121.7 170.6,121.0 165.7,124.3 164.9,128.3 158.1,121.2 152.1,121.5 147.0,116.5 125.7,114.9 118.8,110.8 111.2,99.4 110.6,83.6 114.8,85.8 114.3,82.0Z","M47.9,140.6 50.4,141.0 48.6,142.2 47.9,140.6Z","M25.1,59.6 28.7,59.4 28.8,60.2 25.1,59.6Z","M50.7,65.1 55.7,64.8 51.0,66.0 50.7,65.1Z","M78.0,40.6 78.0,59.4 85.1,62.2 89.0,60.4 100.0,68.2 98.9,70.4 91.8,63.8 86.7,63.6 80.3,60.9 65.8,58.2 56.6,61.7 58.8,57.4 43.1,68.0 30.1,70.9 45.9,62.2 36.1,62.7 29.3,59.0 28.5,55.9 38.4,50.4 23.8,48.7 36.6,47.8 27.6,42.2 46.8,37.3 78.0,40.6Z","M16.5,52.4 19.0,52.6 22.6,53.4 20.9,54.0 16.5,52.4Z","M534.7,81.6 519.9,90.2 520.5,95.3 508.4,93.4 497.3,98.7 489.8,92.5 484.0,93.0 477.0,88.8 471.9,90.0 471.9,97.4 465.0,96.4 460.6,90.8 466.1,89.5 466.1,86.3 458.2,87.2 452.9,83.2 455.1,79.1 457.2,80.3 461.5,76.6 482.7,78.4 479.9,76.1 482.9,72.0 498.1,69.2 506.9,73.0 513.8,71.0 520.1,78.3 526.8,77.9 534.7,81.6Z","M471.9,97.4 471.9,90.0 477.0,88.8 484.0,93.0 489.8,92.5 496.5,98.7 501.9,95.5 500.8,97.0 506.1,98.3 495.4,100.8 495.7,105.7 477.3,94.5 471.9,97.4Z","M642.0,185.2 655.3,192.2 654.4,194.8 661.4,201.2 649.5,195.3 642.1,198.2 642.0,185.2Z","M661.9,185.0 665.7,189.5 661.3,185.5 661.9,185.0Z","M664.3,188.3 659.4,192.6 656.6,191.5 664.3,188.3Z","M669.5,190.7 672.0,193.1 671.8,193.6 670.3,193.1 669.5,190.7Z","M642.0,185.2 642.1,198.2 635.2,196.8 637.3,194.6 635.9,190.8 626.0,188.2 624.0,185.6 627.4,184.4 621.0,181.9 628.0,181.6 630.9,186.7 634.9,183.4 642.0,185.2Z","M609.9,197.8 608.9,200.3 606.9,200.5 608.0,198.6 609.9,197.8Z","M629.4,192.4 628.2,192.3 629.0,190.9 629.4,192.4Z","M595.8,171.7 598.0,178.2 595.6,178.4 592.3,188.0 580.4,185.9 579.3,176.0 581.0,178.5 587.6,177.6 591.7,171.4 595.8,171.7Z","M615.8,186.8 620.9,186.2 621.7,187.7 615.8,186.8Z","M614.0,186.3 612.4,187.2 612.0,186.4 614.0,186.3Z","M615.9,175.7 617.4,177.7 616.2,181.8 614.8,178.0 615.9,175.7Z","M599.7,179.7 610.5,177.2 600.1,181.0 606.7,181.2 603.0,183.8 606.3,190.7 601.9,185.3 599.6,191.3 597.5,185.6 599.7,179.7Z","M600.6,200.5 597.9,199.1 599.8,198.7 600.6,200.5Z","M599.8,197.6 604.0,196.9 605.8,196.2 605.5,197.3 599.8,197.6Z","M595.8,196.2 598.3,197.4 593.5,198.1 595.8,196.2Z","M570.7,193.7 585.2,193.9 591.4,196.7 570.7,193.7Z","M555.0,169.5 572.2,186.1 571.6,191.7 565.2,188.4 550.6,169.0 555.0,169.5Z","M222.7,285.3 224.5,287.7 229.9,289.4 222.7,289.7 222.7,285.3Z","M244.7,240.4 243.0,248.9 246.4,253.8 241.5,257.4 235.3,257.7 234.5,262.1 229.8,262.1 233.1,265.1 225.4,271.1 228.7,274.5 221.7,281.5 223.7,284.7 216.2,284.0 213.2,278.6 217.6,269.6 215.7,264.5 223.2,229.0 227.5,223.7 234.3,224.1 244.4,230.3 242.8,234.2 248.6,234.8 251.7,231.1 252.7,233.8 244.7,240.4Z","M222.7,285.3 222.7,289.7 226.1,289.8 223.7,291.2 210.7,285.7 217.8,288.1 222.7,285.3Z","M220.8,215.2 226.0,226.0 218.9,242.7 220.4,248.4 215.7,264.5 217.6,269.6 213.2,278.6 216.2,284.0 222.9,284.6 217.1,287.7 210.1,284.5 208.8,277.3 211.7,273.9 208.7,273.3 214.6,264.8 211.3,266.4 220.8,215.2Z","M418.7,189.0 421.5,196.7 417.5,197.1 416.7,203.6 419.4,206.5 404.3,202.2 403.5,194.6 394.9,196.1 392.7,191.8 384.4,191.6 392.0,187.1 398.9,169.9 419.4,170.8 422.3,175.6 418.7,189.0Z","M443.2,183.4 442.0,174.4 449.9,170.0 457.9,161.1 457.9,157.2 462.2,156.0 457.2,169.3 443.2,183.4Z","M438.4,189.4 427.8,181.9 430.1,176.2 428.0,171.5 430.6,169.0 436.2,172.8 443.7,172.2 443.2,183.4 438.4,189.4Z","M410.1,159.5 407.6,162.7 406.9,162.1 403.9,154.8 407.8,148.8 410.0,136.0 433.7,136.0 436.8,144.0 433.7,146.1 427.9,162.6 425.5,155.5 422.7,160.4 410.1,159.5Z","M407.7,140.8 407.8,148.8 403.9,154.8 405.7,157.7 390.6,165.2 387.1,151.3 391.8,139.2 389.7,134.3 407.7,140.8Z","M216.6,140.6 216.6,143.9 211.1,143.3 215.3,142.7 213.6,140.2 216.6,140.6Z","M217.2,144.8 216.8,140.2 223.4,142.8 217.2,144.8Z","M717.5,37.8 720.0,37.0 720.0,38.3 717.5,37.8Z","M458.2,87.2 453.4,90.8 457.2,96.4 455.6,97.7 433.4,89.5 440.1,80.8 423.6,75.8 422.6,73.9 425.4,73.3 421.7,68.9 414.6,65.1 418.2,59.9 416.1,59.0 423.0,54.3 420.1,52.9 418.1,46.1 420.0,44.6 417.2,41.9 424.3,40.2 442.1,45.1 436.8,48.0 426.4,46.7 434.0,52.3 434.4,49.7 439.2,51.0 444.2,47.0 447.9,47.9 446.9,42.9 452.5,43.5 452.7,46.7 467.4,42.3 479.9,43.4 481.1,40.3 497.0,43.8 493.4,37.9 499.9,33.9 505.6,35.6 503.7,37.2 507.3,43.2 502.6,47.4 504.8,47.7 510.1,44.5 506.2,37.1 509.3,34.3 512.7,37.7 515.2,35.5 523.0,36.5 521.0,32.7 568.7,24.6 588.3,28.3 578.8,31.6 614.0,32.9 622.6,38.4 624.5,36.3 639.7,37.0 638.3,35.2 640.9,34.3 678.0,38.3 681.9,41.1 720.0,42.1 720.0,50.0 714.8,50.8 718.5,55.4 700.7,60.2 687.1,60.3 684.0,63.5 686.4,64.8 684.2,70.3 673.6,78.0 671.8,66.5 688.9,54.9 680.2,58.9 678.6,56.5 673.4,57.1 668.4,60.5 670.1,61.7 644.4,61.9 630.3,70.5 642.7,73.8 640.1,83.1 629.7,93.2 621.6,95.6 622.1,90.1 626.2,89.7 630.1,83.0 622.0,84.4 615.3,80.5 611.9,74.4 607.1,73.1 600.4,74.5 601.5,76.1 595.8,81.0 577.0,81.4 557.7,75.9 554.5,80.5 544.5,78.4 534.7,81.6 526.8,77.9 520.1,78.3 513.8,71.0 506.9,73.0 498.1,69.2 482.9,72.0 479.9,76.1 482.7,78.4 461.5,76.6 457.2,80.3 455.1,79.1 452.9,83.2 458.2,87.2Z","M542.4,19.3 551.9,17.5 560.4,20.4 555.5,22.5 542.4,19.3Z","M562.5,21.5 570.7,22.6 558.9,24.2 562.5,21.5Z","M633.9,29.5 642.9,27.8 650.2,28.9 633.9,29.5Z","M656.4,29.3 661.5,29.8 652.2,29.7 656.4,29.3Z","M639.7,33.3 644.1,32.3 647.2,33.6 644.2,33.6 639.7,33.3Z","M449.7,18.8 460.1,18.2 463.0,18.6 455.2,20.0 449.7,18.8Z","M405.5,71.3 401.8,71.4 399.3,71.1 402.5,69.6 405.5,71.3Z","M467.0,32.5 482.3,27.5 497.7,26.9 477.0,31.4 470.8,35.3 475.1,38.6 463.2,37.1 468.9,32.7 467.0,32.5Z","M645.8,72.6 649.3,82.0 646.3,81.4 647.0,87.7 644.2,88.1 643.4,73.4 645.8,72.6Z","M0.0,42.1 20.2,48.0 14.1,51.5 2.6,47.8 0.0,50.0 0.0,42.1Z","M4.8,37.5 0.0,38.3 0.0,37.0 4.8,37.5Z","M424.9,89.3 427.4,87.6 433.1,89.1 427.8,91.3 424.9,89.3Z","M202.2,127.2 204.3,126.3 204.4,126.8 202.2,127.2Z","M203.2,130.8 204.2,129.7 204.9,132.5 203.2,130.8Z","M237.6,283.7 242.9,282.2 244.5,283.1 241.2,284.4 237.6,283.7Z","M380.9,20.7 394.0,19.9 403.1,22.1 391.8,26.5 380.9,20.7Z","M422.2,40.9 396.0,42.9 385.2,51.9 382.1,62.3 371.3,62.8 370.0,56.1 398.4,40.4 416.3,37.6 422.2,40.9Z","M414.8,19.9 406.0,21.2 394.7,19.4 405.8,18.7 414.8,19.9Z","M409.4,24.3 405.0,25.1 401.5,24.6 405.8,23.1 409.4,24.3Z","M266.5,14.7 305.8,13.0 318.3,14.5 296.2,15.6 335.6,17.4 319.9,19.6 324.5,19.7 320.6,22.5 323.1,26.0 316.6,26.7 320.3,27.8 318.7,29.7 321.3,31.4 312.9,33.4 315.4,35.6 310.4,35.3 316.5,38.7 308.9,37.1 307.3,39.5 315.3,39.7 280.4,49.1 274.4,54.6 273.2,59.8 263.5,58.3 256.7,52.7 252.1,45.6 258.3,40.1 250.6,40.8 251.3,38.4 257.2,38.9 248.3,36.7 250.6,34.8 242.8,29.0 223.0,27.9 217.2,26.0 226.5,25.2 213.4,23.9 228.6,21.2 224.0,19.8 234.7,16.5 271.0,16.7 266.5,14.7Z","M497.9,277.2 501.1,278.1 501.1,278.5 497.5,279.6 497.9,277.2Z","M610.2,198.8 611.9,196.9 614.7,196.8 610.2,198.8Z","M392.7,237.2 399.8,236.9 399.8,229.5 403.2,233.5 411.3,231.0 418.9,224.2 422.4,224.5 423.9,228.7 421.4,233.5 425.7,233.5 416.4,245.5 400.1,249.6 396.8,248.3 392.7,237.2Z","M418.0,237.9 416.2,241.1 414.0,239.8 416.1,237.7 418.0,237.9Z","M125.7,114.9 147.0,116.5 152.1,121.5 156.7,120.4 165.7,128.3 164.3,135.1 168.2,142.3 177.2,142.2 179.4,138.0 185.9,136.9 184.3,143.5 178.0,144.4 179.1,147.9 175.5,150.9 153.0,143.4 133.7,117.7 130.1,117.2 140.3,134.4 129.9,124.6 131.7,122.9 125.7,114.9Z","M244.7,240.4 252.4,244.1 252.4,248.8 243.1,247.8 244.7,240.4Z","M253.3,247.5 252.4,244.1 244.7,240.4 252.7,232.2 248.4,224.7 244.1,224.2 243.5,212.6 239.7,212.5 239.0,207.6 229.2,203.1 229.3,199.5 218.9,202.0 219.0,199.0 215.6,200.1 212.0,195.0 214.2,190.5 220.2,188.6 220.4,176.6 228.9,178.4 233.3,175.6 230.4,171.9 238.5,169.6 241.9,177.4 254.1,175.8 257.4,171.6 259.2,180.2 270.2,183.1 270.8,185.4 280.0,185.7 288.8,190.3 290.5,194.7 282.7,206.1 278.1,223.9 264.7,229.8 262.2,237.3 253.3,247.5Z","M220.9,201.9 229.3,199.5 229.2,203.1 239.0,207.6 239.7,212.5 243.5,212.6 244.3,219.9 236.4,219.3 234.6,224.5 224.3,225.7 220.8,215.2 220.9,201.9Z","M220.2,188.6 214.2,190.5 212.0,195.0 215.6,200.1 219.0,199.0 222.7,205.1 219.3,216.7 208.0,209.3 197.2,189.5 199.4,186.8 199.1,188.9 202.7,189.1 209.8,180.1 213.9,184.6 219.9,185.5 220.2,188.6Z","M226.2,177.5 220.4,176.6 220.2,188.6 219.9,185.5 205.2,179.2 202.0,176.6 205.7,172.3 205.1,163.0 217.2,155.2 213.4,161.7 216.1,166.0 225.3,167.8 226.2,177.5Z","M205.3,162.7 204.2,165.6 201.8,162.0 198.2,165.6 194.1,161.0 202.0,160.9 205.3,162.7Z","M192.7,158.1 194.1,163.5 188.1,158.2 192.7,158.1Z","M192.7,158.1 188.6,157.8 184.7,154.2 193.7,150.0 192.7,158.1Z","M193.7,150.0 185.4,154.0 181.3,151.2 184.2,148.3 193.7,150.0Z","M179.8,152.5 184.6,152.4 184.2,153.7 179.8,152.5Z","M175.5,150.9 179.1,147.9 178.0,144.4 181.7,144.4 183.5,148.5 181.3,151.2 175.5,150.9Z","M181.5,148.2 183.8,143.3 182.1,148.2 181.5,148.2Z","M238.5,169.6 230.4,171.9 233.3,175.6 227.3,178.6 224.4,174.4 225.3,167.8 216.1,166.0 214.2,159.1 216.1,156.8 217.3,156.4 215.9,160.3 217.5,161.7 220.1,155.7 223.6,158.9 236.2,158.6 240.5,163.3 238.5,169.6Z","M246.9,176.2 240.7,176.4 240.0,170.0 237.2,168.1 240.5,163.3 245.7,168.1 243.9,171.9 246.9,176.2Z","M251.0,175.4 246.9,176.2 244.8,173.3 245.7,168.1 252.1,168.5 251.0,175.4Z","M256.7,171.7 254.1,175.8 251.0,175.4 252.1,168.5 256.7,171.7Z","M365.0,77.7 376.2,82.0 372.1,86.5 374.9,92.6 363.7,95.3 356.2,93.2 357.6,88.0 350.8,82.6 356.8,82.7 356.1,80.4 365.0,77.7Z","M377.6,96.8 378.8,94.0 378.5,97.2 377.6,96.8Z","M209.3,180.3 202.7,189.1 199.1,188.9 199.8,178.5 209.3,180.3Z","M225.8,143.0 228.8,143.5 225.6,144.1 225.8,143.0Z","M203.3,143.5 206.2,143.2 207.6,144.2 203.3,143.5Z","M195.5,133.6 203.3,135.0 211.6,139.4 204.5,140.3 196.4,134.7 190.1,136.2 195.5,133.6Z","M422.4,224.5 416.0,223.0 410.5,215.5 414.1,215.9 420.5,211.0 425.7,213.4 422.4,224.5Z","M418.9,224.2 411.3,231.0 403.2,233.5 399.8,229.5 401.8,216.5 410.5,215.5 418.9,224.2Z","M401.8,216.5 399.8,236.9 392.7,237.2 383.5,214.6 410.2,215.2 401.8,216.5Z","M332.3,153.0 324.7,150.5 330.8,146.8 337.0,155.1 326.6,155.2 332.3,153.0Z","M337.0,155.1 336.7,149.2 348.9,149.0 347.1,130.1 368.5,141.7 367.3,148.9 352.0,153.1 349.2,159.3 343.9,159.6 341.7,155.4 337.0,155.1Z","M325.9,138.0 334.1,137.3 336.1,128.1 342.6,128.2 342.6,125.2 350.2,130.1 347.1,130.1 348.9,149.0 335.7,150.8 330.8,146.8 327.1,147.7 325.9,138.0Z","M365.4,167.5 361.5,159.1 365.7,155.5 367.6,158.5 365.4,167.5Z","M389.7,134.3 391.8,139.2 387.1,151.3 388.4,155.0 386.2,152.8 378.0,154.3 370.9,152.3 367.2,156.7 362.0,154.3 360.7,150.1 367.3,148.9 368.5,141.7 384.0,133.1 389.7,134.3Z","M365.4,167.5 368.7,152.5 386.2,152.8 389.2,155.8 383.5,166.0 378.5,167.1 377.0,170.5 371.8,171.5 365.4,167.5Z","M389.0,154.3 390.9,160.0 387.9,160.9 390.9,164.6 389.0,170.5 391.9,176.5 379.3,175.4 377.5,169.0 383.5,166.0 389.0,154.3Z","M361.8,158.0 363.7,167.7 362.1,168.1 359.9,158.6 361.8,158.0Z","M360.0,158.0 362.1,168.1 354.3,170.0 354.1,158.1 360.0,158.0Z","M343.9,159.6 354.3,160.7 354.3,170.0 344.6,171.3 343.9,159.6Z","M332.6,154.8 341.7,155.4 343.4,164.6 339.0,163.3 337.8,159.9 333.5,162.2 329.7,157.9 332.6,154.8Z","M326.6,155.2 332.6,154.8 332.5,156.4 329.7,157.9 326.6,155.2Z","M339.5,163.2 344.9,168.6 344.6,171.3 337.1,166.4 339.5,163.2Z","M333.5,162.2 337.8,159.9 339.5,163.2 337.1,166.4 333.5,162.2Z","M349.2,159.3 351.4,153.5 357.9,150.1 364.4,154.7 361.8,158.0 354.1,158.1 354.3,160.7 349.2,159.3Z","M414.7,169.5 404.8,171.9 398.9,169.9 392.0,175.5 388.9,169.1 390.6,165.2 405.7,157.7 414.7,169.5Z","M396.9,173.0 392.0,187.1 383.8,190.1 383.0,185.5 388.9,182.7 386.2,175.5 391.9,176.5 394.3,172.5 396.9,173.0Z","M382.6,175.5 388.6,177.6 388.9,182.7 382.2,188.0 377.6,182.2 382.6,175.5Z","M379.3,175.4 382.6,175.5 382.6,177.9 379.0,178.0 379.3,175.4Z","M421.5,196.7 426.5,199.4 426.4,207.9 420.4,209.6 414.1,215.9 406.4,215.0 403.9,205.8 408.0,205.8 407.8,201.9 419.4,206.5 416.9,198.3 421.5,196.7Z","M425.5,198.5 428.6,200.3 431.4,209.2 430.1,213.6 425.4,207.4 425.5,198.5Z","M429.1,203.0 440.6,200.6 441.6,209.4 429.6,219.6 430.9,228.2 424.1,233.5 422.4,224.5 425.7,213.4 420.4,209.6 426.4,207.9 430.1,213.6 429.1,203.0Z","M423.7,231.7 421.4,233.5 422.1,231.5 423.7,231.7Z","M383.8,190.1 385.3,190.0 384.4,191.6 383.8,190.1Z","M384.6,192.2 392.7,191.8 394.9,196.1 403.5,194.6 404.3,202.2 408.0,202.5 408.0,205.8 403.9,205.8 406.4,215.0 383.5,214.6 387.5,202.6 384.6,192.2Z","M418.0,185.7 421.5,186.7 418.7,189.0 418.0,185.7Z","M431.4,114.6 429.9,116.3 429.8,121.0 428.5,117.6 431.4,114.6Z","M433.2,111.6 430.3,113.8 432.9,110.8 433.2,111.6Z","M459.1,204.9 460.8,211.4 454.2,229.9 450.8,231.2 446.7,225.6 447.9,214.8 459.1,204.9Z","M431.1,115.2 429.9,117.3 430.4,114.9 431.1,115.2Z","M326.3,153.7 329.8,152.2 332.3,153.0 326.3,153.7Z","M379.0,119.4 375.0,111.8 379.0,105.3 382.1,105.8 380.3,111.3 383.0,113.7 379.0,119.4Z","M342.6,125.2 342.7,122.3 357.4,115.5 355.7,109.7 357.6,108.6 376.8,106.1 375.0,111.8 379.6,121.2 378.6,127.8 384.0,133.1 366.3,141.9 342.6,125.2Z","M431.1,115.2 437.6,113.2 438.4,115.7 434.0,117.0 436.0,119.0 432.1,121.6 429.8,121.0 431.1,115.2Z","M463.2,131.5 468.0,131.8 472.5,128.6 470.0,135.0 464.0,134.0 463.2,131.5Z","M463.2,129.6 461.5,129.0 462.6,127.8 463.2,129.6Z","M454.6,119.9 456.8,122.9 453.1,121.8 454.6,119.9Z","M449.4,121.6 437.6,113.2 442.0,111.2 442.6,107.3 449.5,105.7 452.2,108.6 450.8,112.1 457.1,120.1 449.4,121.6Z","M470.0,140.0 472.8,130.2 479.6,135.4 475.4,142.1 466.2,146.7 464.0,142.0 470.0,140.0Z","M694.5,211.5 693.3,210.8 693.3,209.3 694.5,211.5Z","M567.0,158.7 566.0,151.5 575.2,152.9 572.5,158.1 567.0,158.7Z","M570.4,151.5 566.0,151.5 565.2,155.6 560.2,153.2 558.4,161.5 564.3,167.6 562.3,168.6 556.3,163.3 559.2,156.2 554.8,143.1 560.2,139.2 562.1,145.0 569.4,145.1 570.4,151.5Z","M574.8,151.6 570.4,151.5 567.9,143.5 562.1,145.0 560.2,139.2 563.3,135.4 568.9,138.5 567.8,141.5 574.6,148.2 574.8,151.6Z","M562.3,136.3 554.8,143.1 559.2,156.2 557.1,160.1 554.3,146.1 548.4,147.9 544.6,137.0 554.7,123.5 557.4,125.0 555.2,132.2 562.3,136.3Z","M568.7,159.0 575.0,155.3 575.1,149.6 564.3,135.1 570.7,133.3 576.1,136.9 571.3,141.9 577.8,149.4 578.4,156.7 570.3,162.8 568.7,159.0Z","M621.3,95.2 615.1,100.5 616.4,103.3 609.4,103.8 610.2,98.9 621.3,95.2Z","M612.3,104.5 616.7,102.8 618.2,109.8 613.0,111.2 612.3,104.5Z","M535.5,81.4 544.5,78.4 554.5,80.5 557.7,75.9 577.0,81.4 593.4,80.2 591.5,84.5 599.5,85.9 583.7,89.8 580.8,94.3 569.9,96.8 552.7,94.5 550.6,91.5 541.9,89.4 541.9,86.2 535.5,81.4Z","M554.7,123.5 545.3,135.9 542.3,133.0 544.8,130.0 537.1,127.1 537.8,136.6 534.0,137.0 520.6,148.2 519.7,159.3 515.1,164.1 507.1,148.0 505.3,137.3 500.9,138.2 496.4,132.6 502.1,131.3 499.0,126.1 510.5,115.5 507.5,111.4 515.7,109.0 517.5,117.0 522.2,119.6 520.2,122.4 526.6,125.3 536.1,127.2 537.5,123.8 539.5,126.6 544.1,126.3 543.4,124.5 552.2,121.1 554.7,123.5Z","M542.3,133.0 544.7,138.7 542.8,134.5 538.1,135.9 537.1,127.1 544.8,130.0 542.3,133.0Z","M540.0,123.4 544.1,126.3 537.7,125.8 540.0,123.4Z","M536.2,124.2 534.5,127.2 520.2,122.4 523.1,119.2 536.2,124.2Z","M515.7,109.0 507.5,111.4 510.5,115.5 499.0,126.1 502.1,131.3 483.0,129.8 486.6,126.5 481.7,120.3 492.7,120.2 498.6,116.2 503.7,107.0 510.3,105.7 515.7,109.0Z","M482.4,108.7 501.6,103.0 503.7,106.5 510.3,105.7 502.5,107.9 498.6,116.2 492.7,120.2 481.7,120.3 482.4,108.7Z","M495.7,105.7 495.4,100.8 501.3,98.1 498.9,100.9 507.4,101.1 510.0,105.2 503.7,106.5 501.6,103.0 495.7,105.7Z","M500.8,97.0 508.4,93.4 520.5,95.3 507.4,101.1 498.9,100.9 506.1,98.3 500.8,97.0Z","M465.0,96.4 468.2,95.4 474.2,97.4 477.3,94.5 493.0,105.3 484.5,109.5 474.7,103.9 467.8,105.6 465.4,99.9 469.5,98.1 465.0,96.4Z","M457.1,120.1 450.8,112.1 452.2,108.6 448.2,101.1 456.1,100.8 461.7,106.3 473.2,103.8 482.2,107.0 481.7,120.3 486.6,126.5 483.0,129.8 474.8,128.5 473.9,126.1 467.0,126.4 460.2,119.7 457.1,120.1Z","M431.4,114.6 433.5,106.4 444.7,105.5 442.0,111.2 431.4,114.6Z","M453.0,102.5 447.3,99.5 447.2,97.8 451.1,98.4 453.0,102.5Z","M382.1,62.3 385.3,57.4 383.9,53.7 393.5,44.0 401.3,41.8 407.1,44.1 407.8,48.0 395.7,54.5 394.2,57.3 397.6,59.8 391.8,67.8 385.9,69.3 382.1,62.3Z","M416.4,67.7 421.7,68.9 425.4,73.3 422.6,73.9 423.6,75.8 407.1,76.8 407.0,72.2 416.4,67.7Z","M423.6,75.8 440.1,80.8 439.5,84.2 430.0,88.5 423.4,86.6 417.4,89.4 420.0,87.2 417.3,83.8 404.2,83.2 407.1,76.8 423.6,75.8Z","M407.0,72.2 408.1,78.6 405.6,81.9 392.4,79.2 388.1,74.0 395.2,70.3 407.0,72.2Z","M394.0,83.8 389.3,87.1 379.0,85.8 385.9,85.1 387.2,82.2 394.0,83.8Z","M404.2,83.2 402.0,87.4 392.4,86.3 394.0,83.8 404.2,83.2Z","M413.2,83.6 417.3,83.8 420.0,87.2 416.5,89.0 413.2,83.6Z","M413.2,83.6 419.2,89.4 417.1,92.6 405.9,92.4 400.4,87.7 406.3,83.8 413.2,83.6Z","M413.0,68.8 407.0,72.2 402.1,67.9 409.7,67.3 413.0,68.8Z","M414.6,65.1 416.4,67.7 413.0,68.8 402.1,67.9 405.0,64.5 414.6,65.1Z","M416.0,61.0 414.6,65.1 406.7,61.6 411.7,60.8 416.0,61.0Z","M388.2,72.5 390.0,77.8 384.5,79.5 387.2,82.2 385.9,85.1 374.9,84.8 376.2,82.0 372.1,79.7 374.2,72.6 379.8,70.0 388.2,72.5Z","M405.9,97.3 405.9,92.4 417.1,92.6 416.0,96.0 405.9,97.3Z","M412.6,109.4 409.4,110.2 407.0,109.4 407.4,108.6 412.6,109.4Z","M400.3,100.8 413.2,96.9 405.3,99.5 408.1,104.7 405.0,107.2 400.3,100.8Z","M449.5,105.7 419.4,107.7 415.3,106.7 412.3,101.1 427.0,96.0 445.2,96.8 449.6,100.6 449.5,105.7Z","M412.2,96.3 416.0,96.0 418.0,97.4 412.7,99.7 412.2,96.3Z","M402.0,98.3 398.8,99.5 399.5,94.6 401.0,95.6 402.0,98.3Z","M393.1,87.0 398.8,89.5 391.5,90.4 396.9,95.0 387.3,89.7 393.1,87.0Z","M373.5,84.9 380.7,87.0 372.0,87.5 373.5,84.9Z","M371.6,79.8 372.4,81.1 371.3,80.9 371.6,79.8Z","M369.9,77.0 371.3,80.9 365.0,77.7 369.9,77.0Z","M373.8,73.0 372.3,78.4 366.6,77.3 369.4,73.8 373.8,73.0Z","M341.9,96.2 347.2,97.2 344.3,106.3 340.9,102.5 341.9,96.2Z","M345.1,105.8 347.2,97.2 341.2,93.9 366.0,95.1 355.7,106.7 349.2,108.1 345.1,105.8Z","M347.6,72.3 346.4,75.5 340.0,76.4 340.6,72.2 344.9,69.7 347.6,72.3Z","M688.9,220.2 694.2,224.3 688.1,220.2 688.9,220.2Z","M681.8,196.6 683.1,199.6 681.2,196.6 681.8,196.6Z","M680.7,198.8 679.7,199.6 679.4,198.5 680.7,198.8Z","M676.7,194.6 679.8,197.1 676.4,194.8 676.7,194.6Z","M717.0,255.4 709.3,262.6 709.4,254.8 705.3,249.1 711.9,255.1 717.0,255.4Z","M693.4,272.4 705.6,261.0 708.5,262.7 701.2,271.8 693.4,272.4Z","M655.4,261.6 655.8,266.4 652.1,267.1 649.5,261.4 655.4,261.6Z","M622.7,243.0 596.0,250.1 590.1,248.4 591.6,244.4 586.7,232.2 588.5,232.6 587.5,225.0 601.7,219.4 611.4,208.5 619.2,209.9 624.7,202.3 633.0,203.7 631.0,210.0 640.4,215.4 645.0,201.3 652.8,217.9 661.5,224.8 667.1,236.2 660.0,254.9 652.6,258.1 641.3,256.0 636.4,248.8 633.7,250.5 635.6,245.8 632.0,249.8 622.7,243.0Z","M523.6,165.0 520.7,168.1 520.3,160.4 521.7,161.5 523.6,165.0Z","M580.7,142.6 577.3,141.3 581.6,139.8 580.7,142.6Z","M520.5,95.3 519.9,90.2 535.5,81.4 541.9,86.2 541.9,89.4 550.6,91.5 552.7,94.5 569.9,96.8 578.5,95.0 583.7,92.5 583.7,89.8 599.3,86.6 591.0,83.7 604.5,73.1 611.9,74.4 615.3,80.5 622.0,84.4 630.1,83.0 626.2,89.7 622.1,90.1 621.3,95.2 602.1,102.2 603.3,98.1 595.1,102.5 599.4,105.7 604.7,105.1 598.3,110.2 603.8,116.6 603.4,123.5 597.3,130.9 580.9,139.3 570.7,133.3 563.3,135.4 563.6,137.7 558.5,135.8 555.2,132.2 557.4,125.0 552.2,121.1 537.6,125.4 517.5,117.0 517.8,111.4 507.4,101.1 520.5,95.3Z","M603.0,129.4 602.4,134.4 601.5,136.1 600.2,132.9 603.0,129.4Z","M373.7,88.0 387.6,87.0 385.2,91.8 396.8,99.3 396.6,100.4 393.7,99.1 391.4,104.2 390.8,99.9 380.4,92.2 374.9,92.6 373.7,88.0Z","M389.5,103.7 390.2,106.8 384.9,104.8 385.1,103.7 389.5,103.7Z","M376.3,98.1 379.6,99.0 377.6,102.2 376.3,98.1Z","M379.8,70.0 377.1,70.1 376.2,66.9 381.2,64.5 379.8,70.0Z","M384.7,67.8 384.2,70.4 382.1,69.3 381.8,68.4 384.7,67.8Z","M348.7,70.9 344.9,71.9 344.9,69.7 348.7,70.9Z","M353.8,73.2 347.7,66.4 350.0,62.7 356.1,64.6 353.8,68.1 363.4,74.5 362.9,77.4 348.4,79.7 353.2,77.1 349.5,76.0 350.8,73.0 353.8,73.2Z","M331.0,47.1 332.8,49.7 322.7,53.0 314.5,52.1 316.4,51.2 312.1,50.2 315.5,49.2 311.3,48.8 331.0,47.1Z","M449.9,97.5 460.8,99.5 457.8,103.4 451.2,100.2 449.9,97.5Z","M451.5,101.1 450.9,102.3 449.6,100.6 451.5,101.1Z","M439.9,93.1 450.9,95.0 453.3,97.6 443.1,96.9 439.9,93.1Z","M601.7,154.6 600.6,153.1 603.1,153.9 601.7,154.6Z","M606.0,162.0 605.9,158.2 608.2,157.5 606.0,162.0Z","M612.8,163.2 610.8,168.8 607.2,164.3 603.8,165.6 610.8,160.5 612.8,163.2Z","M599.4,158.9 594.3,163.3 599.0,157.3 599.4,158.9Z","M604.7,143.6 603.5,151.3 607.9,152.4 608.2,154.9 599.8,149.2 601.4,143.0 604.7,143.6Z","M604.0,159.1 603.8,156.2 606.2,156.8 604.0,159.1Z","M608.5,154.9 611.6,157.9 609.6,159.7 608.5,154.9Z","M560.2,167.1 565.9,169.0 568.5,177.4 562.8,174.5 560.2,167.1Z","M598.4,169.2 591.7,171.4 589.2,177.1 579.7,177.3 590.7,171.4 593.5,166.2 598.4,169.2Z","M590.9,169.1 590.7,171.4 589.3,172.0 588.4,170.9 590.9,169.1Z","M387.6,87.0 392.4,86.3 393.1,87.0 390.7,89.1 387.6,87.0Z","M415.5,39.7 422.3,55.3 416.1,59.0 402.6,58.6 403.1,53.6 410.8,49.8 407.1,44.1 401.3,41.8 409.5,42.7 415.5,39.7Z","M405.1,81.8 395.7,84.5 393.8,83.1 397.1,81.0 405.1,81.8Z","M390.0,77.8 395.1,79.3 397.7,81.0 388.7,82.9 385.0,80.9 390.0,77.8Z","M432.9,151.2 436.8,144.0 446.2,154.6 440.1,151.0 432.9,151.2Z","M642.7,97.2 640.5,109.7 631.6,113.1 630.2,110.8 622.0,112.2 624.0,113.7 620.4,117.2 618.8,113.4 638.9,103.6 640.6,97.6 642.7,97.2Z","M643.9,88.9 651.1,93.5 639.9,96.9 643.9,88.9Z","M624.7,113.1 627.8,111.3 629.5,112.4 626.0,114.6 624.7,113.1Z","M243.7,220.4 244.1,224.2 251.4,228.0 248.6,234.8 242.8,234.2 244.4,230.3 234.6,224.5 236.4,219.3 243.7,220.4Z","M464.0,142.0 466.2,146.7 464.3,148.8 447.0,154.7 446.8,144.8 454.0,146.1 464.0,142.0Z","M429.3,123.9 438.4,115.7 454.9,122.0 464.0,134.0 470.4,134.6 470.0,140.0 454.0,146.1 446.8,144.8 445.6,147.3 429.3,123.9Z","M262.7,336.1 272.2,337.0 273.3,340.1 251.7,341.3 262.7,336.1Z","M227.4,340.5 238.8,339.3 240.9,340.1 239.7,342.0 227.4,340.5Z","M210.1,324.1 215.9,322.4 219.5,317.8 223.3,322.8 210.1,324.1Z","M155.3,323.8 166.4,323.9 167.6,325.0 158.4,325.0 155.3,323.8Z","M119.5,328.2 115.2,326.6 122.6,327.0 119.5,328.2Z","M108.2,327.5 106.9,326.5 111.9,327.7 108.2,327.5Z","M32.6,337.2 37.5,336.8 41.6,339.0 37.7,339.3 32.6,337.2Z","M720.0,349.4 720.0,360.0 0.0,360.0 1.9,348.3 73.8,350.1 52.8,347.4 54.3,344.1 46.3,342.2 67.2,340.7 49.3,338.1 43.3,333.8 57.3,334.8 67.8,333.0 67.6,330.8 89.6,328.6 132.1,327.4 144.9,330.4 159.8,329.7 152.6,325.2 210.2,327.7 225.3,325.0 222.9,319.4 224.5,314.7 232.7,309.8 244.4,306.5 228.7,315.9 236.4,321.4 238.3,327.4 218.8,333.3 205.5,333.4 212.7,335.8 204.0,338.4 243.6,346.4 302.9,340.7 300.6,338.5 288.7,338.9 288.4,336.7 325.0,330.3 329.1,326.3 346.3,321.9 414.2,320.9 427.7,317.0 437.3,319.6 469.1,311.6 482.9,315.9 497.8,315.9 499.3,318.5 495.6,320.6 498.1,321.4 495.9,323.7 499.7,324.5 507.7,319.7 536.0,312.4 551.6,314.8 565.7,311.1 572.4,313.9 587.2,311.8 599.7,314.5 630.1,310.6 634.9,313.9 651.0,313.8 702.4,323.4 687.1,332.5 694.0,337.5 683.5,338.3 679.6,341.9 698.8,347.7 720.0,349.4Z","M427.9,109.9 425.9,109.2 429.2,108.7 427.9,109.9Z","M426.0,110.9 426.8,109.7 428.0,110.0 426.0,110.9Z","M355.7,109.7 357.4,115.5 342.7,122.3 342.4,125.8 337.2,126.2 330.5,137.0 326.0,137.2 331.1,127.5 340.9,120.1 342.7,113.5 348.1,108.5 355.7,109.7Z","M433.7,136.0 410.0,136.0 410.3,116.9 428.5,117.6 428.3,124.4 424.6,120.5 433.7,136.0Z","M410.0,136.0 407.7,140.8 391.7,133.2 388.3,135.0 380.6,131.2 379.9,117.2 383.0,113.7 398.2,119.5 401.7,114.6 409.8,116.2 410.0,136.0Z","M455.6,164.0 449.9,170.0 439.1,173.2 432.3,171.1 425.9,164.4 432.9,151.2 435.8,150.1 443.2,153.1 443.5,157.9 447.4,161.6 455.6,164.0Z","M443.5,157.9 446.6,155.2 445.6,158.1 443.5,157.9Z","M457.9,157.2 455.6,164.0 445.1,158.9 446.3,157.1 448.2,159.1 457.9,157.2Z","M427.8,181.9 419.2,182.7 422.5,172.4 429.0,172.9 427.8,181.9Z","M420.8,182.3 421.5,184.6 418.0,185.7 418.6,183.2 420.8,182.3Z","M397.1,94.7 392.9,91.9 391.9,89.5 398.7,90.3 397.1,94.7Z","M401.5,95.9 405.9,97.3 401.2,97.8 401.5,95.9Z","M397.7,88.2 405.4,90.8 405.1,95.1 398.4,93.0 397.7,88.2Z","M398.4,93.0 398.7,96.2 396.9,95.0 398.4,93.0Z","M401.2,96.3 401.3,93.6 403.6,94.6 403.2,95.5 401.2,96.3Z","M236.1,159.8 238.2,158.3 238.1,159.8 236.1,159.8Z","M421.7,173.0 416.0,171.2 407.8,162.8 411.6,159.2 422.7,160.4 426.4,155.6 427.9,162.6 425.9,164.4 430.6,169.0 421.7,173.0Z"];

// Atlas v0.19: source-aware chronology, explicit geographic points and case comparison.
// UI talks only to authenticated Atlas endpoints; map geometry is bundled offline.
const stOverlay=document.createElement('div');stOverlay.hidden=true;stOverlay.className='atlas-st-overlay';
stOverlay.innerHTML='<section class="atlas-st-dialog" role="dialog" aria-modal="true" aria-labelledby="atlasStTitle"><header class="atlas-st-head"><div><strong id="atlasStTitle">TEMPORAL / GEOSPATIAL INTELLIGENCE</strong><small>Evidence-linked observations · Local map · Graph history</small></div><button id="atlasStClose" type="button">Close ✕</button></header><div class="atlas-st-tabs" id="atlasStTabs"></div><main class="atlas-st-body" id="atlasStBody"></main><footer class="atlas-st-footer"><span>ATLAS / SPACETIME · NO EXTERNAL MAP REQUESTS</span><span id="atlasStStatus">Ready</span></footer></section>';
document.body.append(stOverlay);
const stBody=document.getElementById('atlasStBody'),stStatus=document.getElementById('atlasStStatus'),stTabs=document.getElementById('atlasStTabs');
let stTab='timeline',stData=null,stEpoch=0,stFilter='',stDateFrom='',stDateTo='',stSelectedPin='';
// View state is scoped to one investigation and survives map filter redraws/tab switches.
const stMapView={projectId:null,zoom:1,cx:360,cy:180};
function stMapReset(){stMapView.zoom=1;stMapView.cx=360;stMapView.cy=180}


const stTabNames=[['timeline','Timeline'],['map','Map'],['observations','Observations'],['compare','Historical comparison'],['history','Historical intelligence']];
function stE(tag,cls='',text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=String(text);return e}
function stBtn(label,fn,kind=''){const b=stE('button','atlas-st-btn '+kind,label);b.type='button';b.onclick=fn;return b}
function stField(title,kind='text',value=''){const w=stE('label','atlas-st-field'),caption=stE('span','',title);const i=kind==='textarea'?document.createElement('textarea'):document.createElement('input');if(kind!=='textarea')i.type=kind;i.value=value;w.append(caption,i);return [w,i]}
function stMsg(text){stStatus.textContent=text}
function stClose(){stOverlay.hidden=true;stEpoch++}
document.getElementById('atlasStClose').onclick=stClose;
stOverlay.addEventListener('pointerdown',event=>{if(event.target===stOverlay)stClose()});
function stUrl(s=''){return `/api/projects/${encodeURIComponent(activeProjectId)}/spacetime${s}`}
async function stOpen(tab='timeline'){if(!activeProjectId){toast('Open an investigation first');return}if(stMapView.projectId!==activeProjectId){stMapReset();stMapView.projectId=activeProjectId;stSelectedPin=''}stTab=tab;stOverlay.hidden=false;await stRefresh()}
async function stRefresh(){const epoch=++stEpoch;stMsg('Loading dated observations…');try{await settleWrites();const response=await api(stUrl());if(epoch!==stEpoch||stOverlay.hidden)return;stData=response;stDraw();stMsg('Loaded · graph revision '+response.projectVersion)}catch(err){if(epoch!==stEpoch)return;stMsg('Unable to load: '+err.message);stBody.replaceChildren(stE('p','atlas-st-warning',err.message))}}
function stDraw(){stTabs.replaceChildren();for(const [id,name] of stTabNames){const b=stE('button','atlas-st-tab'+(stTab===id?' active':''),name);b.onclick=()=>{stTab=id;stDraw()};b.setAttribute('role','tab');b.setAttribute('aria-selected',String(stTab===id));stTabs.append(b)}stBody.replaceChildren();if(stTab==='timeline')stDrawTimeline();else if(stTab==='map')stDrawMap();else if(stTab==='observations')stDrawObservations();else if(stTab==='compare')void stDrawComparison();else if(stTab==='history')void stDrawHistory()}
function stSummary(){const div=stE('div','atlas-st-summary');for(const [n,v] of [['Dated records',stData.summary.total],['Mapped records',stData.summary.geolocated],['With source',stData.summary.sourceLinked],['Observations',stData.observations.length]]){const b=stE('div');b.append(stE('strong','',v),stE('small','',n));div.append(b)}return div}
function stFilteredItems(){return stData.items.filter(row=>(!stFilter||row.title.toLowerCase().includes(stFilter.toLowerCase())||row.origin.toLowerCase().includes(stFilter.toLowerCase()))&&(!stDateFrom||row.startAt.slice(0,10)>=stDateFrom)&&(!stDateTo||row.startAt.slice(0,10)<=stDateTo))}
function stFilters(){const bar=stE('div','atlas-st-toolbar');const search=stE('input','atlas-st-input');search.placeholder='Filter by title or source type';search.value=stFilter;search.oninput=()=>{const cursor=search.selectionStart;stFilter=search.value;stDraw();const next=stBody.querySelector('.atlas-st-toolbar input[type=text]');if(next){next.focus();next.setSelectionRange(cursor,cursor)}};const from=stE('input','atlas-st-input');from.type='date';from.value=stDateFrom;from.title='From date';from.onchange=()=>{stDateFrom=from.value;stDraw()};const to=stE('input','atlas-st-input');to.type='date';to.value=stDateTo;to.title='To date';to.onchange=()=>{stDateTo=to.value;stDraw()};bar.append(search,from,to,stBtn('Clear filters',()=>{stFilter='';stDateFrom='';stDateTo='';stDraw()}));return bar}
function stSource(row){const block=stE('div');block.append(stE('strong','',row.title));block.append(stE('small','',`${row.startAt} · ${row.origin} · ${row.confidence}`));if(row.locationLabel)block.append(stE('small','',row.locationLabel));if(row.citation)block.append(stE('small','',row.citation));if(row.sourceUrl){try{const u=new URL(row.sourceUrl);if(['http:','https:'].includes(u.protocol)){const a=stE('a','atlas-st-link','View public source ↗');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';block.append(a)}}catch{}}return block}
function stDrawTimeline(){stBody.append(stSummary(),stFilters());const items=stFilteredItems(),list=stE('div','atlas-st-timeline');if(stData.summary.truncated)stBody.append(stE('p','atlas-st-warning','Displaying the latest 500 records. Older records remain in the database.'));if(!items.length)list.append(stE('p','','No dated records match this filter. Add an observation or use transforms with dated source records.'));
 for(const row of [...items].reverse()){const line=stE('div','atlas-st-row');line.append(stSource(row));const commands=stE('div','atlas-st-actions');if(row.latitude!==null&&row.longitude!==null)commands.append(stBtn('View map',()=>{stSelectedPin=row.id;stTab='map';stDraw()}));line.append(commands);list.append(line)}stBody.append(list)}
const stNS='http://www.w3.org/2000/svg';
function stSvg(tag,attrs){const el=document.createElementNS(stNS,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));return el}
function stDrawMap(){stBody.append(stSummary(),stFilters());stBody.append(stE('p','','Locations are plotted only when coordinates were explicitly recorded. Phone regions, inferred places and graph layout coordinates are never mapped.'));
 const wrap=stE('div','atlas-st-map-wrap'),svg=stSvg('svg',{viewBox:'0 0 720 360',class:'atlas-st-map',role:'group',tabindex:'0','aria-label':'Interactive offline world map. Use plus or minus to zoom, arrow keys to pan, and zero to reset.'});
 svg.append(stSvg('rect',{x:0,y:0,width:720,height:360,fill:'#091620'}));
 for(let lon=-180;lon<=180;lon+=30){const x=(lon+180)*2;svg.append(stSvg('line',{x1:x,x2:x,y1:0,y2:360,stroke:'#213842','stroke-width':'.65','vector-effect':'non-scaling-stroke'}))}
 for(let lat=-60;lat<=60;lat+=30){const y=(90-lat)*2;svg.append(stSvg('line',{x1:0,x2:720,y1:y,y2:y,stroke:'#213842','stroke-width':'.65','vector-effect':'non-scaling-stroke'}))}
 for(const path of atlasWorldPaths){svg.append(stSvg('path',{d:path,fill:'#132832',stroke:'#42606a','stroke-width':'.24','vector-effect':'non-scaling-stroke',opacity:'.9'}))}
 const pins=stData.observations.map(o=>({...o,origin:'Analyst observation'})).filter(x=>(!stFilter||x.title.toLowerCase().includes(stFilter.toLowerCase()))&&(!stDateFrom||x.startAt.slice(0,10)>=stDateFrom)&&(!stDateTo||x.startAt.slice(0,10)<=stDateTo)&&x.latitude!==null&&x.longitude!==null),info=stE('div','atlas-st-marker-info',`${pins.length} located observations. Select a pin to inspect the source.`);
 const controls=stE('div','atlas-st-map-controls'),buttons=stE('div','atlas-st-map-buttons'),hint=stE('span','atlas-st-map-hint','Drag to pan · Scroll or pinch to zoom · Arrow keys to pan');
 const minus=stBtn('−',()=>zoomTo(stMapView.zoom/1.5)),plus=stBtn('+',()=>zoomTo(stMapView.zoom*1.5)),reset=stBtn('Reset',()=>{stMapReset();applyView()}),fit=stBtn('Fit points',fitPoints),level=stE('output','atlas-st-map-level');
 minus.setAttribute('aria-label','Zoom out');plus.setAttribute('aria-label','Zoom in');reset.setAttribute('aria-label','Reset map view');fit.setAttribute('aria-label','Fit visible observations');level.setAttribute('aria-label','Map zoom level');
 buttons.append(minus,level,plus,reset,fit);controls.append(buttons,hint);
 const markers=[];
 function clamp(v,lo,hi){return Math.max(lo,Math.min(hi,v))}
 function applyView(){const zoom=clamp(stMapView.zoom,1,16);stMapView.zoom=zoom;
  const w=720/zoom,h=360/zoom;stMapView.cx=clamp(stMapView.cx,w/2,720-w/2);stMapView.cy=clamp(stMapView.cy,h/2,360-h/2);
  svg.setAttribute('viewBox',`${stMapView.cx-w/2} ${stMapView.cy-h/2} ${w} ${h}`);
  for(const {circle,id} of markers)circle.setAttribute('r',String((id===stSelectedPin?7.5:5.5)/zoom));
  level.textContent=zoom.toFixed(1)+'×';minus.disabled=zoom<=1.000001;plus.disabled=zoom>=15.999999;
 }
 function zoomTo(target,anchor){const before=stMapView.zoom,after=clamp(target,1,16);
  if(anchor&&after!==before){stMapView.cx=anchor.x+(stMapView.cx-anchor.x)*before/after;stMapView.cy=anchor.y+(stMapView.cy-anchor.y)*before/after}
  stMapView.zoom=after;applyView();
 }
 function worldPoint(event){const transform=svg.getScreenCTM();if(!transform)return {x:stMapView.cx,y:stMapView.cy};const pt=svg.createSVGPoint();pt.x=event.clientX;pt.y=event.clientY;return pt.matrixTransform(transform.inverse())}
 function pan(dx,dy){const transform=svg.getScreenCTM();if(!transform)return;stMapView.cx-=dx/transform.a;stMapView.cy-=dy/transform.d;applyView()}
 function fitPoints(){if(!pins.length){stMapReset();applyView();return}
  const xs=pins.map(p=>(p.longitude+180)*2),ys=pins.map(p=>(90-p.latitude)*2),xMin=Math.min(...xs),xMax=Math.max(...xs),yMin=Math.min(...ys),yMax=Math.max(...ys);
  // Keep generous geographical context around pins; city/country centroids are not device locations.
  const width=Math.max(48,(xMax-xMin)*1.25),height=Math.max(36,(yMax-yMin)*1.25);
  stMapView.zoom=clamp(Math.min(720/width,360/height),1,12);stMapView.cx=(xMin+xMax)/2;stMapView.cy=(yMin+yMax)/2;applyView();
 }
 for(const p of pins){const x=(p.longitude+180)*2,y=(90-p.latitude)*2,chosen=p.id===stSelectedPin;
  const circle=stSvg('circle',{cx:x,cy:y,r:5.5,class:'atlas-st-pin'+(chosen?' active':''),'vector-effect':'non-scaling-stroke'});
  circle.setAttribute('tabindex','0');circle.setAttribute('role','button');circle.setAttribute('aria-label',`${p.title}, ${p.latitude}, ${p.longitude}`);
  // Show the exact source text and geo caveats instead of treating approximate locations as targets.
  const display=()=>{stSelectedPin=p.id;info.replaceChildren(stSource(p));if(p.notes)info.append(stE('p','',p.notes));for(const marker of markers)marker.circle.setAttribute('class','atlas-st-pin');circle.setAttribute('class','atlas-st-pin active');applyView()};
  circle.addEventListener('click',display);circle.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();display()}});svg.append(circle);markers.push({circle,id:p.id});
  if(chosen)display();
 }
 svg.addEventListener('wheel',event=>{event.preventDefault();const speed=event.deltaMode===1?3:100;zoomTo(stMapView.zoom*Math.pow(1.2,-event.deltaY/speed),worldPoint(event))},{passive:false});
 svg.addEventListener('dblclick',event=>{event.preventDefault();zoomTo(stMapView.zoom*1.5,worldPoint(event))});
 svg.addEventListener('keydown',event=>{let consumed=true;switch(event.key){case '+':case '=':zoomTo(stMapView.zoom*1.5);break;case '-':case '_':zoomTo(stMapView.zoom/1.5);break;case '0':stMapReset();applyView();break;case 'ArrowLeft':pan(38,0);break;case 'ArrowRight':pan(-38,0);break;case 'ArrowUp':pan(0,38);break;case 'ArrowDown':pan(0,-38);break;default:consumed=false}if(consumed)event.preventDefault()});
 // Pointer Events support mouse dragging, one-finger panning and two-finger pinch zoom.
 const pointers=new Map();
 function mid(a,b){return {x:(a.x+b.x)/2,y:(a.y+b.y)/2}}
 function distance(a,b){return Math.hypot(a.x-b.x,a.y-b.y)}
 svg.addEventListener('pointerdown',event=>{if(event.pointerType!=='touch'&&event.button!==0)return;if(event.target.closest('.atlas-st-pin'))return;
  pointers.set(event.pointerId,{x:event.clientX,y:event.clientY});svg.setPointerCapture(event.pointerId);svg.classList.add('is-panning')});
 svg.addEventListener('pointermove',event=>{const old=pointers.get(event.pointerId);if(!old)return;
  const previous=[...pointers.values()],next={x:event.clientX,y:event.clientY};pointers.set(event.pointerId,next);
  if(pointers.size===1){pan(next.x-old.x,next.y-old.y)}
  else if(pointers.size===2){const current=[...pointers.values()],anchor=mid(...previous),updated=mid(...current),a=distance(...previous),b=distance(...current);
   if(a>0&&b>0)zoomTo(stMapView.zoom*b/a,worldPoint({clientX:anchor.x,clientY:anchor.y}));pan(updated.x-anchor.x,updated.y-anchor.y)
  }
 });
 function endPointer(event){pointers.delete(event.pointerId);if(!pointers.size)svg.classList.remove('is-panning');if(svg.hasPointerCapture(event.pointerId))svg.releasePointerCapture(event.pointerId)}
 svg.addEventListener('pointerup',endPointer);svg.addEventListener('pointercancel',endPointer);
 wrap.append(svg);stBody.append(controls,wrap,info);applyView();if(!pins.length)stBody.append(stE('p','','No geolocated observations. Add an observation with latitude and longitude in the Observations tab.'));
}
function stDrawObservations(){stBody.append(stSummary());const actions=stE('div','atlas-st-actions');actions.append(stBtn('Add dated observation',()=>stCreateForm(),'primary'));stBody.append(actions);
 if(!stData.observations.length)stBody.append(stE('p','','No manual observations recorded yet. Dated relationships may still appear in the Timeline tab.'));
 for(const o of [...stData.observations].reverse()){const row=stE('div','atlas-st-row'),detail=stSource({...o,origin:o.kind});if(o.entityIds?.length)detail.append(stE('small','',`Linked entities: ${o.entityIds.map(id=>project.nodes.find(n=>n.id===id)?.label||id).join(', ')}`));const act=stE('div','atlas-st-actions');act.append(stBtn('Delete…',()=>void stDelete(o),'danger'));row.append(detail,act);stBody.append(row)}
}
function stCreateForm(){stBody.replaceChildren(stE('h3','','Record a dated observation'),stE('p','','Only manually supplied locations are mapped; a country inferred from a number or domain is not an observed location.'));
 const grid=stE('div','atlas-st-grid'),fields={};function add(key,label,type='text',value='',wide=false){const [wrap,input]=stField(label,type,value);if(wide)wrap.classList.add('wide');grid.append(wrap);fields[key]=input}
 add('title','Observation title');const kindWrap=stE('label','atlas-st-field');kindWrap.append(stE('span','','Record category'));const kind=stE('select');for(const k of ['Observation','Event','Publication','Infrastructure change','Hypothesis']){const o=new Option(k,k);kind.append(o)}kindWrap.append(kind);grid.append(kindWrap);fields.kind=kind;
 add('startAt','Start date / timestamp (ISO-8601 with timezone)','text');fields.startAt.placeholder='2026-11-05 or 2026-11-05T14:00:00+02:00';add('endAt','End date / timestamp (optional)','text');fields.endAt.placeholder='2026-11-06 or offset-aware timestamp';add('latitude','Latitude (-90 to 90)','number');fields.latitude.step='any';add('longitude','Longitude (-180 to 180)','number');fields.longitude.step='any';add('locationLabel','Location label');add('citation','Source citation');add('sourceUrl','Public source URL');add('notes','Notes','textarea','',true);
 const confidence=stE('select');for(const c of ['Unverified','Probable','Documented'])confidence.append(new Option(c,c));const confidenceWrap=stE('label','atlas-st-field');confidenceWrap.append(stE('span','','Evidence assessment'),confidence);grid.append(confidenceWrap);fields.confidence=confidence;
 const entity=stE('select'),entityWrap=stE('label','atlas-st-field');entity.append(new Option('No linked entity',''));for(const node of project.nodes)entity.append(new Option(node.label+' · '+node.type,node.id));entityWrap.append(stE('span','','Link to entity'),entity);grid.append(entityWrap);
 stBody.append(grid);const actions=stE('div','atlas-st-actions');const submit=stBtn('Save observation',async()=>{const latitude=fields.latitude.value.trim(),longitude=fields.longitude.value.trim();const payload={title:fields.title.value.trim(),kind:fields.kind.value,startAt:fields.startAt.value,endAt:fields.endAt.value,latitude:latitude===''?null:Number(latitude),longitude:longitude===''?null:Number(longitude),locationLabel:fields.locationLabel.value.trim(),citation:fields.citation.value.trim(),sourceUrl:fields.sourceUrl.value.trim(),notes:fields.notes.value.trim(),entityIds:entity.value?[entity.value]:[],confidence:fields.confidence.value,projectVersion:serverVersion};
  if(!payload.title||!payload.startAt){stMsg('Title and start date required');return}
  if((latitude===''||longitude==='')&&latitude!==longitude){stMsg('Coordinates must be entered together');return}
  submit.disabled=true;try{await settleWrites();payload.projectVersion=serverVersion;await api(stUrl('/observations'),{method:'POST',body:JSON.stringify(payload)});await activateServerProject(activeProjectId);stTab='observations';await stRefresh();stMsg('Dated observation saved')}catch(err){stMsg('Unable to save: '+err.message);submit.disabled=false}
 },'primary');actions.append(submit,stBtn('Cancel',()=>stDraw()));stBody.append(actions)
}
async function stDelete(o){if(!confirm(`Remove the observation "${o.title}"? This does not delete graph entities.`))return;try{await settleWrites();await api(stUrl('/observations/'+encodeURIComponent(o.id)+'/delete'),{method:'POST',body:JSON.stringify({projectVersion:serverVersion})});await activateServerProject(activeProjectId);await stRefresh();stMsg('Observation removed')}catch(err){stMsg('Deletion failed: '+err.message)}}
// v0.29.4: separate asserted event dates from Atlas recording dates and compare saved states.
async function stDrawHistory(){
 const projectId=activeProjectId,epoch=stEpoch;
 stBody.append(stE('h3','','Historical intelligence'),stE('p','','Read-only review of evidence clocks and saved graph snapshots. An observation date is a source/analyst assertion, not independent historical verification. Snapshot changes are changes in saved Atlas graph states, not proof of DNS or ownership changes.'));
 const root=stE('div','atlas-st-history');stBody.append(root);
 try{
  const result=await api(stUrl('/history'));
  if(stTab!=='history'||stOverlay.hidden||epoch!==stEpoch||projectId!==activeProjectId)return;
  const summary=stE('div','atlas-st-summary');
  for(const [label,count] of [['Dated / recorded evidence',result.summary.datedRecords],['Saved snapshots',result.summary.snapshots],['Changed intervals',result.summary.changedIntervals]]){
   const item=stE('div');item.append(stE('strong','',count),stE('small','',label));summary.append(item)
  }root.append(summary);
  for(const note of result.notes)root.append(stE('p','atlas-st-history-notice',note));
  if(result.summary.truncatedRecords||result.summary.snapshotsTruncated)root.append(stE('p','atlas-st-warning','Only the latest bounded history is displayed. Earlier records and snapshot intervals may not be included.'));
  root.append(stE('h3','','Evidence chronology'));
  const toolbar=stE('div','atlas-st-toolbar');
  const axis=stE('select','atlas-st-input');axis.setAttribute('aria-label','Chronology time axis');
  axis.append(new Option('Event time (source assertion)','eventAt'),new Option('Recorded time (Atlas timestamp)','recordedAt'));
  const filter=stE('input','atlas-st-input');filter.placeholder='Filter evidence text';filter.setAttribute('aria-label','Search historical evidence');
  toolbar.append(axis,filter);root.append(toolbar);
  const list=stE('div','atlas-st-history-events');root.append(list);
  const renderEvents=()=>{
   list.replaceChildren();const selected=axis.value;
   const rows=result.events.filter(item=>(item.title+' '+item.origin+' '+item.citation).toLowerCase().includes(filter.value.trim().toLowerCase()))
    .sort((a,b)=>(a[selected]||'9999').localeCompare(b[selected]||'9999')||a.id.localeCompare(b.id));
   if(!rows.length)list.append(stE('p','','No evidence entries match the filter.'));
   for(const row of rows){
    const item=stE('section','atlas-st-row atlas-st-history-row'),body=stE('div');
    body.append(stE('strong','',row.title),stE('small','',row.origin+' · '+row.confidence));
    body.append(stE('small','',`Event: ${row.eventAt||'Unknown'} · Recorded: ${row.recordedAt||'Unknown'}`));
    if(row.citation)body.append(stE('small','',row.citation));
    if(row.entityIds.length)body.append(stE('small','',`Linked entity IDs: ${row.entityIds.join(', ')}`));
    if(row.sourceUrl){try{const url=new URL(row.sourceUrl);if(['https:','http:'].includes(url.protocol)&&!url.username&&!url.password){const link=stE('a','atlas-st-link','Open source');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';body.append(link)}}catch{}}
    item.append(body);list.append(item)
   }
  };
  axis.onchange=renderEvents;filter.oninput=renderEvents;renderEvents();
  root.append(stE('h3','','Saved graph-state transitions'));
  root.append(stE('p','','Each interval compares two saved case snapshots or the latest snapshot to the current graph. Layout-only movements do not count. Expanding a change shows the saved field values for analyst inspection.'));
  if(!result.intervals.length)root.append(stE('p','','No saved snapshots yet. Create snapshots in Case → Snapshots to build a historical comparison.'));
  for(const interval of result.intervals){
   const details=stE('details','atlas-st-history-interval');
   const title=stE('summary','',`${interval.from.name} (rev ${interval.from.revision}) → ${interval.to.name} (rev ${interval.to.revision}) · ${interval.totalChanges} changes · ${interval.counts.infrastructureRelationships} infrastructure links`);
   details.append(title);
   details.append(stE('small','',`Saved snapshot: ${interval.from.savedAt||'Unknown'} · Destination: ${interval.to.savedAt||'Current saved graph (no snapshot time)'}`));
   for(const [kind,values] of [['Entities',interval.counts.entities],['Relationships',interval.counts.relationships]])details.append(stE('small','',`${kind}: +${values.added} / −${values.removed} / ~${values.modified}`));
   if(interval.truncatedChanges)details.append(stE('p','atlas-st-warning','Change detail limited to first 60 records; counts include all changes.'));
   for(const change of interval.changes){
    const row=stE('details','atlas-st-history-change');
    row.append(stE('summary','',`${change.change.toUpperCase()} · ${change.recordType} · ${change.category}: ${change.title}`));
    const fields=stE('pre','',JSON.stringify({before:change.before,after:change.after},null,2));row.append(fields);details.append(row)
   }
   root.append(details)
  }
  stMsg(`Historical review · ${result.summary.datedRecords} evidence entries · ${result.summary.intervals} saved-state intervals`)
 }catch(err){if(stTab==='history'&&epoch===stEpoch&&projectId===activeProjectId){root.append(stE('p','atlas-st-warning',err.message));stMsg('Historical review unavailable')}}
}
async function stDrawComparison(){stBody.append(stE('p','','Compare the graph stored in a Case Management snapshot with the current graph. Coordinate-only node moves are excluded. Manual spacetime records are not part of graph snapshots.'));
 const picker=stE('select'),actions=stE('div','atlas-st-toolbar');actions.append(stE('span','','Baseline snapshot: '),picker);stBody.append(actions);
 try{const snapshots=await api(`/api/projects/${encodeURIComponent(activeProjectId)}/snapshots`);if(stTab!=='compare')return;
  for(const s of snapshots)picker.append(new Option(`${s.name} · revision ${s.graphVersion}`,s.id));if(!snapshots.length){stBody.append(stE('p','','No saved snapshots. Create one under Case → Snapshots first.'));return}
  const result=stE('div','atlas-st-comparison');stBody.append(stBtn('Compare graph states',async()=>{result.replaceChildren();try{const d=await api(stUrl('/compare/'+encodeURIComponent(picker.value)));for(const [label,part] of [['Entities',d.entities],['Relationships',d.relationships]]){const box=stE('section');box.append(stE('h4','',label));for(const key of ['added','removed','modified'])box.append(stE('div','atlas-st-ids',`${key}: ${part[key].length}${part[key].length?' · '+part[key].slice(0,50).join(', '):''}`));result.append(box)}stMsg(`Compared snapshot revision ${d.snapshotVersion} with revision ${d.currentVersion}`)}catch(err){stMsg(err.message)}},'primary'),result)
 }catch(err){stBody.append(stE('p','atlas-st-warning',err.message))}
}
opsMenu('Spacetime', [['Timeline',()=>void stOpen('timeline'),''],['Geospatial map',()=>void stOpen('map'),''],['Record observation…',()=>void stOpen('observations'),''],['Historical comparison',()=>void stOpen('compare'),''],['Historical intelligence',()=>void stOpen('history'),'']]);
const stPreviousExecute=opsExecute;
opsExecute=async function(raw){const tokens=opsTokens(String(raw||'').trim()),a=tokens[0]?.toLowerCase(),b=tokens[1]?.toLowerCase();if(a==='time'||a==='geo'){opsPrint('atlas > '+raw,'prompt');if((a==='time'&&['timeline','open'].includes(b))||(a==='geo'&&b==='timeline')){void stOpen('timeline');return opsPrint('Opened investigation timeline')}if(a==='geo'&&['map','open'].includes(b)){void stOpen('map');return opsPrint('Opened offline geospatial view')}if((a==='time'||a==='geo')&&b==='add'){void stOpen('observations');return opsPrint('Opened dated observation register')}if(a==='time'&&b==='compare'){void stOpen('compare');return opsPrint('Opened historical case comparison')}if(a==='time'&&b==='history'){void stOpen('history');return opsPrint('Opened historical intelligence')}return opsPrint('Usage: time timeline | time compare | time history | time add | geo map | geo add','error')}return stPreviousExecute(raw)};
opsCompletions.push('time timeline','time compare','time history','time add','geo map','geo add');
if(typeof opsBrandCaption!=='undefined'&&opsBrandCaption)opsBrandCaption.textContent='OSINT / INVESTIGATION / ANALYSIS · __ATLAS_VERSION__';

// Atlas v0.20: read-only public record monitoring + persistent in-app notifications.
const monOverlay=document.createElement('div');monOverlay.hidden=true;monOverlay.className='atlas-mon-overlay';
monOverlay.innerHTML='<section class="atlas-mon-dialog" role="dialog" aria-modal="true" aria-labelledby="monTitle"><header class="atlas-mon-head"><div><strong id="monTitle">RESEARCH MONITORING</strong><small>Scheduled public records · Source-linked differences · No automatic graph edits</small></div><button class="atlas-mon-btn" id="monClose" type="button">Close ✕</button></header><nav class="atlas-mon-tabs" id="monTabs"></nav><main class="atlas-mon-body" id="monBody"></main><footer class="atlas-mon-footer"><span>ATLAS / MONITORING · PUBLIC APIs ONLY</span><span id="monStatus" role="status">Ready</span></footer></section>';
document.body.append(monOverlay);
const monBody=document.getElementById('monBody'),monTabs=document.getElementById('monTabs'),monStatus=document.getElementById('monStatus');
const monE=(tag,cls='',text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=String(text);return el};
const monB=(text,fn,kind='')=>{const b=monE('button','atlas-mon-btn '+kind,text);b.type='button';b.onclick=fn;return b};
const monPath=(sub='')=>`/api/projects/${encodeURIComponent(activeProjectId)}/${sub}`;
let monTab='dashboard',monData={monitors:[],notifications:[],catalog:null,dashboard:null,operations:null},monHistoryId=null,monEpoch=0;
const monSay=text=>{monStatus.textContent=String(text)};
function monClose(){monOverlay.hidden=true;monEpoch++}
document.getElementById('monClose').onclick=monClose;
monOverlay.addEventListener('pointerdown',e=>{if(e.target===monOverlay)monClose()});
function monSelect(label,values){const holder=monE('label');holder.append(monE('span','',label));const sel=document.createElement('select');for(const [value,txt] of values){const opt=monE('option','',txt);opt.value=value;sel.append(opt)}holder.append(sel);return [holder,sel]}
async function monOpen(tab='dashboard'){
 if(!activeProjectId){toast('Open an investigation first');return}
 monTab=tab;monHistoryId=null;monOverlay.hidden=false;await monRefresh();
}
async function monRefresh(){const epoch=++monEpoch;monSay('Loading monitoring data…');try{
 await settleWrites();
 const [catalog,monitors,notifications,dashboard,operations]=await Promise.all([
  api('/api/monitoring/catalog'),api(monPath('monitors')),api(monPath('monitor-notifications')),api(monPath('monitoring/dashboard')),api(monPath('monitoring/operations'))]);
 if(epoch!==monEpoch||monOverlay.hidden)return;
 monData={catalog,monitors,notifications,dashboard,operations};await monDraw();
 monSay(catalog.scheduledEnabled?'Scheduling enabled · checked on server':'Automatic scheduling disabled · manual checks available');
 }catch(err){if(epoch!==monEpoch)return;monBody.replaceChildren(monE('p','atlas-mon-error',err.message));monSay('Monitoring unavailable')}
}
async function monDraw(){monTabs.replaceChildren();for(const [id,name] of [['dashboard','Intelligence dashboard'],['operations','Operations & trends'],['digests','Policies & digests'],['monitors','Monitors'],['notifications','Changes & notifications'],['history','Check history'],['promotions','Graph promotions']]){
 const b=monE('button',monTab===id?'active':'',name);b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(monTab===id));b.onclick=()=>{monTab=id;void monDraw()};monTabs.append(b)
 }monBody.replaceChildren();if(monTab==='dashboard')monDrawDashboard();else if(monTab==='operations')monDrawOperations();else if(monTab==='digests')await monDrawDigests();else if(monTab==='monitors')monDrawMonitors();else if(monTab==='notifications')monDrawNotifications();else if(monTab==='promotions')await monDrawPromotions();else await monDrawHistory();
}
// v0.33.2: case-scoped, policy-filtered, evidence-linked local intelligence digests.
// Preview is read-only. No email, webhooks, provider calls, alert edits or graph writes.
async function monDrawDigests(){
 monBody.append(monE('h3','','Monitoring policies & intelligence digests'));
 monBody.append(monE('p','atlas-mon-info','Select which recorded changes appear in case digests. Changes to a policy do not silence, delete or alter alerts. Digests are locally issued snapshots, not verified findings or external notifications.'));
 try{
   const [policy,preview,editions]=await Promise.all([
     api(monPath('monitoring/digest/policy')),
     api(monPath('monitoring/digest/preview')),
     api(monPath('monitoring/digest/editions'))
   ]);
   if(monTab!=='digests'||monOverlay.hidden)return;
   const policyBox=monE('section','atlas-mon-row');policyBox.append(monE('strong','','Investigation policy · revision '+policy.revision));
   const controls=monE('div','atlas-mon-toolbar');
   const [pW,pS]=monSelect('Minimum priority',[['low','Low · all priorities'],['medium','Medium or high'],['high','High only']]);pS.value=policy.minimumPriority;
   const [dW,dS]=monSelect('UTC lookback period',[[1,'1 day'],[3,'3 days'],[7,'7 days'],[14,'14 days'],[30,'30 days']]);dS.value=String(policy.lookbackDays);
   const [mW,mS]=monSelect('Maximum entries',[[10,'10'],[25,'25'],[50,'50'],[100,'100']]);mS.value=String(policy.maxItems);
   const checkLabel=monE('label');const reviewed=monE('input');reviewed.type='checkbox';reviewed.checked=policy.includeReviewed;
   checkLabel.append(reviewed,monE('span','','Include already-reviewed alerts'));
   controls.append(pW,dW,mW,checkLabel);policyBox.append(controls);
   if(atlasAccessMode==='users'&&atlasAccessRole!=='viewer'){
     policyBox.append(monB('Save policy',async()=>{
       try{
         await api(monPath('monitoring/digest/policy'),{method:'PUT',body:JSON.stringify({
           expectedRevision:policy.revision,minimumPriority:pS.value,includeReviewed:reviewed.checked,
           lookbackDays:Number(dS.value),maxItems:Number(mS.value)
         })});await monDraw();monSay('Policy updated. Existing alerts and issued digests are unchanged.');
       }catch(err){monSay('Policy not saved: '+err.message)}
     },'primary'));
   }else policyBox.append(monE('small','atlas-mon-info','Policy edits and digest issuance require an individual investigation editor.'));
   monBody.append(policyBox);
   const snapshot=preview.snapshot;
   const summary=monE('section','atlas-mon-row');summary.append(monE('strong','','Read-only digest preview · '+snapshot.dateUtc));
   summary.append(monE('small','',`${snapshot.matchedTotal} alerts match · ${snapshot.selectedCount} included · ${snapshot.recurringGroups.length} recorded difference groups`));
   if(snapshot.truncated)summary.append(monE('small','atlas-mon-error','This digest is capped. Review the original monitoring alerts for the full history.'));
   summary.append(monE('small','','Snapshot SHA-256: '+preview.snapshotSha256));
   const rows=monE('div','atlas-mon-policies-preview');
   if(!snapshot.items.length)rows.append(monE('p','atlas-mon-empty','No changes currently match this policy.'));
   for(const item of snapshot.items.slice(0,25)){
     const r=monE('div','atlas-mon-row');
     r.append(monE('strong','',item.subjectLabel+' · '+item.title),
              monE('small','',item.priority+' · '+item.alertAt+' · '+(item.reviewed?'reviewed':'awaiting review')),
              monE('small','','Source recorded: '+item.sourceUrl));rows.append(r);
   }
   if(snapshot.items.length>25)rows.append(monE('small','atlas-mon-info','Showing 25 preview entries; the issued Markdown contains all selected entries.'));
   summary.append(rows);
   if(atlasAccessMode==='users'&&atlasAccessRole!=='viewer')summary.append(monB('Issue immutable digest',async()=>{
     try{
       // A fresh random request key prevents a double-click from creating duplicate editions.
       const bytes=crypto.getRandomValues(new Uint8Array(20));
       const key=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
       const issued=await api(monPath('monitoring/digest/editions'),{method:'POST',body:JSON.stringify({
         expectedPolicyRevision:preview.policyRevision,expectedDigestSha256:preview.snapshotSha256,
         idempotencyKey:key
       })});
       await monDraw();monSay('Monitoring digest issued: '+issued.id);
     }catch(err){monSay('Digest not issued: '+err.message)}
   },'primary'));
   summary.append(monB('Refresh preview',()=>void monDraw()));
   monBody.append(summary);
   monBody.append(monE('h3','','Issued digest editions'));
   if(!editions.length)monBody.append(monE('p','atlas-mon-empty','No digests issued for this investigation.'));
   for(const item of editions){
     const card=monE('section','atlas-mon-row');card.append(monE('strong','',item.dateUtc+' · '+item.selectedCount+' alert(s)'),
       monE('small','',`Issued ${item.createdAt} · policy revision ${item.policyRevision}`),
       monE('small','','SHA-256: '+item.snapshotSha256));
     const link=monE('a','','Download source-linked Markdown');link.href=monPath('monitoring/digest/editions/'+encodeURIComponent(item.id)+'/markdown');
     link.setAttribute('download','');link.rel='noopener';card.append(link);monBody.append(card);
   }
 }catch(err){if(monTab==='digests')monBody.append(monE('p','atlas-mon-error','Digests unavailable: '+err.message))}
}
function monDrawMonitors(){const data=monData,summary=monE('div','atlas-mon-summary');
 for(const value of [data.monitors.length+' monitor(s) configured',data.notifications.filter(x=>!x.read).length+' unread changes',data.catalog.scheduledEnabled?'Automatic checks ON':'Automatic checks OFF'])summary.append(monE('span','',value));monBody.append(summary);
 monBody.append(monE('p','',data.catalog.notice+' Monitoring is read-only: review all changes before editing graph relationships.'));
 // v0.34.2.3 global provider attempt budgets; counts are NOT vendor credits/costs.
 const usageBox=monE('div','atlas-mon-summary');
 usageBox.append(monE('strong','','Provider operations today (UTC)'));
 monBody.append(usageBox);
 void api('/api/transforms/hub').then(hub=>{
  if(monOverlay.hidden||monTab!=='monitors'||!usageBox.isConnected)return;
  const usage=hub?.usage;
  if(!usage?.enabled){usageBox.append(monE('span','','Usage accounting disabled'));return}
  for(const item of (usage.providers||[]).filter(x=>x.attempts||x.limit!==null).slice(0,16)){
   const cap=item.limit===null?'no local cap':String(item.limit);
   usageBox.append(monE('span','',item.provider+': '+item.attempts+' / '+cap+' attempts'+(item.blocked?' · LIMIT REACHED':'')));
  }
  usageBox.append(monE('small','','Atlas counts attempted operations, not vendor-reported credits or charges.'));
 }).catch(()=>usageBox.append(monE('small','','Provider usage currently unavailable')));
 const types=new Set(data.catalog.providers.map(provider=>provider.entityType));
 const candidates=project.nodes.filter(node=>types.has(node.type));
 if(candidates.length){
  const form=monE('div','atlas-mon-toolbar');
  const [eW,eS]=monSelect('Saved entity',candidates.map(node=>[node.id,node.label+' · '+node.type]));
  const [kW,kS]=monSelect('Public provider',[]);
  const [iW,iS]=monSelect('Check interval',[[60,'1 hour'],[360,'6 hours'],[1440,'24 hours'],[10080,'7 days']]);
  const hint=monE('p','fineprint');
  iS.value='1440';
  const selectedProvider=()=>data.catalog.providers.find(provider=>provider.id===kS.value);
  const create=monB('Create monitor',async()=>{
   const provider=selectedProvider();
   if(!provider||provider.unavailableReason)return;
   const allowRecurringPaid=!!provider.recurringPaid;
   if(allowRecurringPaid&&!window.confirm('Allow Atlas to use OpenSanctions credits for this candidate on each check until you pause or remove this monitor?'))return;
   const payload={entityId:eS.value,kind:provider.id,intervalMinutes:Number(iS.value),projectVersion:serverVersion,allowRecurringPaid};
   try{await settleWrites();payload.projectVersion=serverVersion;await api(monPath('monitors'),{method:'POST',body:JSON.stringify(payload)});await monRefresh()}
   catch(err){monSay('Create failed: '+err.message)}
  },'primary');
  const syncProvider=()=>{
   const provider=selectedProvider(),minimum=provider?.minIntervalMinutes||60;
   for(const option of iS.options)option.disabled=Number(option.value)<minimum;
   if(Number(iS.value)<minimum)iS.value=String(minimum);
   create.disabled=!provider||!!provider.unavailableReason;
   hint.textContent=[provider?.inputHint,provider?.unavailableReason].filter(Boolean).join(' ');
  };
  const syncKinds=()=>{
   kS.replaceChildren();
   const node=candidates.find(item=>item.id===eS.value);
   for(const provider of data.catalog.providers.filter(item=>item.entityType===node?.type)){
    kS.add(new Option(provider.label,provider.id));
   }
   syncProvider();
  };
  eS.onchange=syncKinds;kS.onchange=syncProvider;syncKinds();
  form.append(eW,kW,iW,create);monBody.append(form,hint);
 }else monBody.append(monE('p','atlas-mon-empty','Add a supported saved entity to configure a public-source monitor.'));
 if(!data.monitors.length){monBody.append(monE('p','atlas-mon-empty','No monitors configured. Create one above.'));return}
 for(const row of data.monitors){const node=project.nodes.find(n=>n.id===row.entityId),card=monE('div','atlas-mon-row'),left=monE('div');left.append(monE('strong','',`${node?.label||row.entityId} · ${row.kind}`),monE('small','',`${row.enabled?'Enabled':'Paused'} · ${row.status} · every ${row.intervalMinutes} min · Last: ${row.lastCheckedAt||'not checked'}`));
 if(row.lastError)left.append(monE('small','atlas-mon-error',row.lastError));const actions=monE('div','atlas-mon-actions');actions.append(monB('Check now',async()=>{monSay('Contacting public provider…');try{const answer=await api(monPath('monitors/'+encodeURIComponent(row.id)+'/run'),{method:'POST'});await monRefresh();monSay(answer.status==='queued'?'Check queued; refresh shortly for history.':'Check completed: '+answer.status)}catch(err){monSay('Check: '+err.message)}}));actions.append(monB(row.enabled?'Pause':'Resume',async()=>{try{await api(monPath('monitors/'+encodeURIComponent(row.id)+'/state'),{method:'POST',body:JSON.stringify({enabled:!row.enabled})});await monRefresh()}catch(err){monSay(err.message)}}));actions.append(monB('History',()=>{monHistoryId=row.id;monTab='history';void monDraw()}));actions.append(monB('Remove…',async()=>{if(!confirm('Remove this monitor, including its check history and notifications?'))return;try{await api(monPath('monitors/'+encodeURIComponent(row.id)),{method:'DELETE'});await monRefresh()}catch(err){monSay(err.message)}},'danger'));card.append(left,actions);monBody.append(card)}
}
// v0.31.3 — alert priority represents record-change review urgency, not a threat score.
function monPriority(priority){
 const level=['high','medium','low'].includes(priority)?priority:'medium';
 return monE('span','atlas-mon-priority atlas-mon-'+level,level.toUpperCase()+' review priority');
}
function monAlertRow(row){
 const card=monE('div','atlas-mon-row'),left=monE('div'),head=monE('div','atlas-mon-alert-head');
 head.append(monPriority(row.priority),monE('strong','',`${row.read?'Reviewed':'● New'} · ${row.title}`));
 left.append(head,monE('small','',row.createdAt));
 if(row.reviewNote)left.append(monE('small','atlas-mon-reviewed','Review note: '+row.reviewNote));
 if(row.reviewedAt)left.append(monE('small','',`Reviewed: ${row.reviewedAt}`));
 if(row.change)left.append(monE('pre','atlas-mon-diff',JSON.stringify(row.change,null,2)));
 const actions=monE('div','atlas-mon-actions');
 actions.append(monB('View change',()=>{monHistoryId=row.monitorId;monTab='history';void monDraw()}));
 if(!row.read)actions.append(monB('Mark read',async()=>{try{
   await api(monPath('monitor-notifications/'+encodeURIComponent(row.id)+'/read'),{method:'POST'});await monRefresh()
  }catch(e){monSay(e.message)}}));
 if(row.read){actions.append(monB('Reopen review',async()=>{try{
   await api(monPath('monitor-notifications/'+encodeURIComponent(row.id)+'/review'),{method:'POST',body:JSON.stringify({reviewed:false,expectedReviewed:true,expectedRevision:row.reviewRevision,note:''})});await monRefresh()
  }catch(e){monSay(e.message)}}));}
 else actions.append(monB('Review with note…',()=>{
   if(card.querySelector('.atlas-mon-review'))return;
   const form=monE('div','atlas-mon-review');const note=monE('textarea');note.maxLength=500;note.rows=3;note.placeholder='Record the investigation relevance and any verification limitations (required)';
   const save=monB('Save review',async()=>{if(!note.value.trim()){monSay('A review note is required');return}
    try{await api(monPath('monitor-notifications/'+encodeURIComponent(row.id)+'/review'),{method:'POST',body:JSON.stringify({reviewed:true,expectedReviewed:false,expectedRevision:row.reviewRevision,note:note.value.trim()})});await monRefresh()}
    catch(e){monSay('Review failed: '+e.message)}},'primary');
   form.append(note,save);left.append(form);note.focus();
  }));
 // Each transition has an independent immutable record; v0.31.3 notes are not retroactively reconstructed.
 actions.append(monB('Review history',async()=>{
   const old=left.querySelector('.atlas-mon-review-history');if(old){old.remove();return}
   const box=monE('div','atlas-mon-review-history');box.append(monE('small','','Loading review history…'));left.append(box);
   try{
     const events=await api(monPath('monitor-notifications/'+encodeURIComponent(row.id)+'/reviews?limit=30'));
     box.replaceChildren(monE('strong','','Review timeline'));
     if(!events.length)box.append(monE('small','','No review events have been recorded since v0.31.4.'));
     for(const event of events){
       const entry=monE('div','atlas-mon-history-entry');
       entry.append(monE('small','',`${event.createdAt} · ${event.action} · reviewer ${event.reviewerId} · revision ${event.revision}`));
       if(event.note)entry.append(monE('small','','Note: '+event.note));
       box.append(entry);
     }
     if(events.length===30)box.append(monE('small','','Showing the latest 30 review events.'));
   }catch(err){box.replaceChildren(monE('small','atlas-mon-error','History unavailable: '+err.message))}
 }));
 // Evidence citations preserve the observed source change; they do not verify it or write graph facts.
 actions.append(monB('Evidence citations',async()=>{
   const old=left.querySelector('.atlas-mon-evidence-history');if(old){old.remove();return}
   const box=monE('div','atlas-mon-evidence-history');box.append(monE('small','','Loading evidence citations…'));left.append(box);
   try{
     const records=await api(monPath('monitoring/evidence?limit=30&notificationId='+encodeURIComponent(row.id)));
     box.replaceChildren(monE('strong','','Captured evidence citations'));
     if(!records.length)box.append(monE('small','','No citations captured for this alert.'));
     for(const item of records){
       const entry=monE('div','atlas-mon-evidence-entry');
       entry.append(monE('small','',item.createdAt+' · analyst '+item.capturedBy+' · review revision '+item.reviewRevision));
       entry.append(monE('small','','Observed change: '+item.snapshot.subjectLabel+' · '+item.snapshot.monitorKind));
       entry.append(monE('small','','Source: '+item.snapshot.sourceUrl));
       entry.append(monE('small','','Analyst limitations: '+item.analystNote));
       entry.append(monE('small','','SHA-256 snapshot: '+item.snapshotSha256));
       box.append(entry);
     }
   }catch(err){box.replaceChildren(monE('small','atlas-mon-error','Evidence unavailable: '+err.message))}
 }));
 if(row.read && row.reviewNote && Number(row.reviewRevision)>0){
   actions.append(monB('Capture evidence citation…',()=>{
     if(left.querySelector('.atlas-mon-evidence-form'))return;
     const form=monE('div','atlas-mon-evidence-form');
     form.append(monE('small','','Record what the observed change establishes and its verification limitations. No graph write occurs.'));
     const note=monE('textarea');note.rows=3;note.maxLength=500;
     note.placeholder='Analyst limitations / independent verification still required (minimum 10 characters)';
     const save=monB('Save evidence citation',async()=>{
       const statement=note.value.trim();if(statement.length<10){monSay('Evidence note must be at least 10 characters');return}
       try{
         await api(monPath('monitor-notifications/'+encodeURIComponent(row.id)+'/evidence'),
           {method:'POST',body:JSON.stringify({expectedRevision:row.reviewRevision,analystNote:statement})});
         await monRefresh();monSay('Evidence citation saved; no graph changes made.');
       }catch(err){monSay('Evidence capture failed: '+err.message)}
     },'primary');
     form.append(note,save);left.append(form);note.focus();
   }));
 }
 card.append(left,actions);return card;
}
function monDrawDashboard(){
 const d=monData.dashboard;if(!d){monBody.append(monE('p','atlas-mon-error','Dashboard unavailable'));return}
 monBody.append(monE('h3','','Investigation monitoring overview'));
 const stats=monE('div','atlas-mon-summary atlas-mon-dashboard-summary');
 const health=d.monitorHealth||{},priority=d.unreviewedPriority||{};
 for(const metric of [`${d.monitorCount} monitors`,`${d.unreviewedCount} awaiting review`,
   `${priority.high||0} high-priority changes`,`${health.attention||0} monitors need attention`,
   `${health.paused||0} paused · ${health.pending||0} pending`])stats.append(monE('span','',metric));
 monBody.append(stats,monE('p','',d.notice));
 if(!d.scheduledEnabled)monBody.append(monE('p','atlas-mon-info','Automatic scheduling is disabled. Manual checks are available in Monitors.'));
 monBody.append(monE('h3','','Recent changes'));
 if(!d.recentAlerts.length)monBody.append(monE('p','atlas-mon-empty','No confirmed changes yet. A first successful check establishes a baseline.'));
 for(const row of d.recentAlerts)monBody.append(monAlertRow(row));
 if(d.recentAlertsTruncated)monBody.append(monE('p','atlas-mon-info','Showing the 20 most recent alerts. Total counts include older alerts.'));
 monBody.append(monE('h3','','Latest provider checks'));
 if(!d.recentChecks.length)monBody.append(monE('p','atlas-mon-empty','No provider checks have been recorded.'));
 for(const check of d.recentChecks.slice(0,10)){
   const card=monE('div','atlas-mon-row');card.append(monE('strong','',`${check.status.toUpperCase()} · ${check.checkedAt}`));
   if(check.error)card.append(monE('small','atlas-mon-error','Provider check unsuccessful; no change inferred'));monBody.append(card);
 }
 monBody.append(monB('Refresh dashboard',()=>void monRefresh()));
}
// v0.33.0: read-only operations visibility and recurring change clusters.
function monDrawOperations(){
 const d=monData.operations;
 if(!d){monBody.append(monE('p','atlas-mon-error','Operational data unavailable'));return}
 monBody.append(monE('h3','','Monitoring operations & reliability'));
 monBody.append(monE('p','atlas-mon-info',d.notice));
 const h=d.monitorHealth||{},stats=monE('div','atlas-mon-summary');
 for(const item of [`${d.monitorCount} configured`,`${h.healthy||0} healthy`,`${h.attention||0} errors`,
    `${h.overdue||0} overdue`,`${h.stalled||0} stalled`,`${h.paused||0} paused`])stats.append(monE('span','',item));
 monBody.append(stats);
 const services=monE('div','atlas-mon-row');services.append(monE('strong','','Background service telemetry'));
 for(const role of ['worker','scheduler']){
   const item=(d.serviceHeartbeats||{})[role]||{status:'unreported'};
   services.append(monE('small','',`${role}: ${item.status}${item.lastSeenAt?' · last heartbeat '+item.lastSeenAt:''}`));
 }
 const jobs=d.backgroundJobs||{};
 services.append(monE('small','',`Investigation monitor jobs: ${Object.entries(jobs).map(([status,count])=>status+' '+count).join(' · ')||'none recorded'}`));
 const recovery=d.queueRecovery||{};
 services.append(monE('small','',`Queue: ${recovery.readyQueued||0} ready · ${recovery.overdueQueued||0} overdue (>5 min) · ${recovery.delayedRetries||0} scheduled retries · ${recovery.activeLeases||0} active leases · ${recovery.expiredLeases||0} expired leases`));
 if(recovery.overdueQueued||recovery.expiredLeases)services.append(monE('small','atlas-mon-error','Review background jobs and heartbeats before manual recovery. No jobs were modified by this view.'));
 if(!d.scheduledEnabled)services.append(monE('small','atlas-mon-info','Automatic provider scheduling is disabled.'));
 monBody.append(services);
 monBody.append(monE('h3','','Past seven days · recorded check outcomes'));
 const trend=monE('div','atlas-mon-summary');
 for(const day of d.dailyChecks||[])trend.append(monE('span','',`${day.date}: ${day.checks} checks · ${day.errors} errors · ${day.changes} changes`));
 monBody.append(trend,monE('h3','','Per-monitor status · past 24 hours'));
 for(const m of d.monitors||[]){
    const row=monE('div','atlas-mon-row');
    row.append(monE('strong','',m.subjectLabel+' · '+m.kind+' · '+m.state));
    row.append(monE('small','',`${m.checks24h} checks · ${m.errors24h} errors · ${m.changes24h} changes`));
    row.append(monE('small','',`Consecutive failures: ${m.consecutiveErrors}${m.errorStreakTruncated?'+':''}`));
    row.append(monE('small','',`Last checked: ${m.lastCheckedAt||'never'} · Next due: ${m.nextDueAt||'unscheduled'}`));
    row.append(monB('History',()=>{monHistoryId=m.id;monTab='history';void monDraw()}));
    monBody.append(row);
 }
 if(!d.monitors?.length)monBody.append(monE('p','atlas-mon-empty','No monitors configured for this investigation.'));
 monBody.append(monE('h3','','Recurring changes · seven-day sample'));
 monBody.append(monE('p','atlas-mon-info','Matching provider changes are grouped only in this view. Individual alerts, review histories and evidence citations remain separate.'));
 for(const g of d.alertGroups||[]){
   const row=monE('div','atlas-mon-row');
   row.append(monE('strong','',`${g.title} · ${g.totalOccurrences} occurrence(s)`));
   row.append(monPriority(g.priority));
   row.append(monE('small','',`${g.unreviewedOccurrences} awaiting review · ${g.firstSeenAt} – ${g.lastSeenAt}`));
   row.append(monB('View notifications',()=>{monTab='notifications';void monDraw()}));
   monBody.append(row);
 }
 if(!d.alertGroups?.length)monBody.append(monE('p','atlas-mon-empty','No recurring public-record changes in this period.'));
 if(d.alertGroupsTruncated||d.monitorListTruncated)monBody.append(monE('small','atlas-mon-info','Data is bounded; older alerts or monitors may be excluded from this view.'));
 monBody.append(monB('Refresh operations',()=>void monRefresh()));
}
function monDrawNotifications(){const rows=monData.notifications;monBody.append(monE('h3','','Recorded changes requiring analyst review'));
 monBody.append(monE('p','','A change means a public provider returned different records. It does not establish ownership, malicious activity or identity. Nothing is automatically imported into the graph.'));
 if(!rows.length)monBody.append(monE('p','atlas-mon-empty','No changes recorded yet. The first successful check creates a baseline, not an alert.'));
 for(const row of rows)monBody.append(monAlertRow(row))
}
// v0.31.7: approved proposals require separate explicit graph execution.
// Only a sourced Document and an Unverified reference edge are created.
async function monDrawPromotions(){
 monBody.append(monE('h3','','Approved evidence → graph references'));
 monBody.append(monE('p','atlas-mon-info','Captured citations need corroboration and independent approval first. Execution creates a cited Document and an Unverified reference edge, not a proven factual relationship. Reversal is only possible before later graph edits.'));
 const citations=monE('div','atlas-mon-promotion-citations');monBody.append(monE('h4','','Captured evidence citations'),citations);
 try{
   const records=await api(monPath('monitoring/evidence?limit=30'));
   if(monTab!=='promotions')return;
   if(!records.length)citations.append(monE('p','atlas-mon-empty','Capture a reviewed monitoring change as evidence first.'));
   for(const item of records){
     const line=monE('div','atlas-mon-row'),info=monE('div'),buttons=monE('div','atlas-mon-actions');
     info.append(monE('strong','',item.snapshot.alertTitle||item.snapshot.subjectLabel||item.id));
     info.append(monE('small','','Source: '+item.snapshot.sourceUrl+' · snapshot '+item.snapshotSha256));
     const form=monE('div','atlas-mon-promotion-details');info.append(form);
     buttons.append(monB('Verification history / assess…',async()=>{
       try{
         const events=await api(monPath('monitoring/evidence/'+encodeURIComponent(item.id)+'/verifications'));
         form.replaceChildren(monE('strong','','Evidence assessments'));
         for(const event of events)form.append(monE('small','',`Revision ${event.revision} · ${event.assessment} · ${event.assessedBy}: ${event.note}`));
         if(atlasAccessMode!=='users'||atlasAccessRole==='viewer')return;
         const [field,decision]=monSelect('Assessment', [['corroborated','Corroborated'],['disputed','Disputed'],['inconclusive','Inconclusive']]);
         const reference=monE('input');reference.type='url';reference.maxLength=1000;reference.placeholder='Independent HTTPS source URL';
         const note=monE('textarea');note.rows=3;note.maxLength=1000;note.placeholder='Explain your assessment (at least 20 characters)';
         const save=monB('Record assessment',async()=>{
           if(note.value.trim().length<20){monSay('Assessment note must be at least 20 characters');return}
           try{
             await api(monPath('monitoring/evidence/'+encodeURIComponent(item.id)+'/verifications'),
               {method:'POST',body:JSON.stringify({expectedRevision:events[0]?.revision||0,assessment:decision.value,independentSourceUrl:reference.value.trim(),note:note.value.trim()})});
             await monDraw();monSay('Evidence assessment recorded.')
           }catch(err){monSay('Assessment rejected: '+err.message)}
         },'primary');
         form.append(field,reference,note,save);
       }catch(err){form.replaceChildren(monE('small','atlas-mon-error','Assessments unavailable: '+err.message))}
     }));
     if(atlasAccessMode==='users'&&atlasAccessRole!=='viewer')buttons.append(monB('Propose graph reference…',async()=>{
       try{
         const events=await api(monPath('monitoring/evidence/'+encodeURIComponent(item.id)+'/verifications'));
         if(!events.length||events[0].assessment!=='corroborated'){monSay('Current corroborated assessment required');return}
         form.replaceChildren(monE('strong','','Propose a cited graph reference'));
         const targets=project.nodes.filter(n=>String(n.id).length<=36).map(n=>[n.id,n.label+' · '+n.type]);
         if(!targets.length){form.append(monE('small','atlas-mon-error','No compatible saved target entity ID'));return}
         const [field,target]=monSelect('Existing target entity',targets);
         const assertion=monE('textarea');assertion.rows=3;assertion.maxLength=1000;
         assertion.placeholder='Proposed analyst assertion (at least 20 characters)';
         const save=monB('Submit for independent approval',async()=>{
           if(assertion.value.trim().length<20){monSay('Proposed assertion must have 20 characters');return}
           try{
             await api(monPath('monitoring/evidence/'+encodeURIComponent(item.id)+'/promotion-proposals'),
               {method:'POST',body:JSON.stringify({verificationId:events[0].id,targetEntityId:target.value,proposedAssertion:assertion.value.trim()})});
             await monDraw();monSay('Proposal recorded; a separate analyst must approve before graph execution.')
           }catch(err){monSay('Proposal rejected: '+err.message)}
         },'primary');
         form.append(field,assertion,save);
       }catch(err){monSay('Verification lookup failed: '+err.message)}
     }));
     line.append(info,buttons);citations.append(line);
   }
 }catch(err){citations.append(monE('small','atlas-mon-error','Evidence citations unavailable: '+err.message))}
 const holder=monE('div','atlas-mon-promotion-list');monBody.append(monE('h4','','Promotion proposals'),holder);
 try{
   const entries=await api(monPath('monitoring/promotion-proposals?limit=30'));
   if(monTab!=='promotions')return;
   if(!entries.length){holder.append(monE('p','atlas-mon-empty','No evidence promotion proposals recorded.'));return}
   for(const entry of entries){
     const row=monE('div','atlas-mon-row'),left=monE('div'),actions=monE('div','atlas-mon-actions');
     left.append(monE('strong','',entry.status.toUpperCase()+' · target '+entry.targetEntityId));
     left.append(monE('small','',entry.proposedAssertion));
     left.append(monE('small','',`Proposal ${entry.id} · verification ${entry.verificationId}`));
     if(entry.status==='proposed'&&atlasAccessMode==='users'&&atlasAccessRole!=='viewer'){
       for(const decision of ['approved','rejected'])actions.append(monB(decision==='approved'?'Approve proposal…':'Reject proposal…',async()=>{
         const note=prompt('Provide an independent review note (minimum 20 characters):');
         if(!note||note.trim().length<20){monSay('Review note must be at least 20 characters');return}
         if(!confirm('Record '+decision+' decision for this proposal?'))return;
         try{
           await api(monPath('monitoring/promotion-proposals/'+encodeURIComponent(entry.id)+'/decision'),
             {method:'POST',body:JSON.stringify({decision,note:note.trim()})});
           await monDraw();monSay('Independent decision recorded.')
         }catch(err){monSay('Decision refused: '+err.message)}
       },decision==='rejected'?'danger':''));
     }
     if(entry.status==='approved'){
       const details=monE('div','atlas-mon-promotion-details');
       actions.append(monB('Preview graph reference',async()=>{
         try{
           await settleWrites();
           const view=await api(monPath('monitoring/promotion-proposals/'+encodeURIComponent(entry.id)+'/preview'));
           details.replaceChildren();
           if(view.execution){
             const event=view.execution;
             details.append(monE('small','','Recorded execution: '+event.status+' · revision '+event.graphVersionAfter));
             if(event.status==='executed'&&atlasAccessMode==='users'&&atlasAccessRole!=='viewer'){
               details.append(monB('Reverse graph reference…',async()=>{
                 const reason=prompt('Describe why the graph reference should be reversed (minimum 20 characters):');
                 if(!reason||reason.trim().length<20){monSay('A detailed reversal reason is required');return}
                 if(!confirm('Reverse this reference? This is only allowed if the graph is unchanged.'))return;
                 try{await settleWrites();await api(monPath('monitoring/promotion-proposals/'+encodeURIComponent(entry.id)+'/undo'),
                   {method:'POST',body:JSON.stringify({expectedProjectVersion:serverVersion,confirmed:true,reason:reason.trim()})});
                   await activateServerProject(activeProjectId);monTab='promotions';await monDraw();monSay('Evidence reference reversed.')}
                 catch(err){monSay('Reversal refused: '+err.message)}
               },'danger'));
             }
             return;
           }
           details.append(monE('strong','','Graph preview — no write yet'));
           details.append(monE('small','',view.evidenceNode.label+' · '+view.referenceEdge.label+' ('+view.referenceEdge.confidence+')'));
           details.append(monE('small','','Source: '+view.evidenceNode.url));
           details.append(monE('small','','Graph revision '+view.projectVersion+' · snapshot SHA-256 '+view.snapshotSha256));
           if(atlasAccessMode!=='users'||atlasAccessRole==='viewer'){
             details.append(monE('small','atlas-mon-info','Execution requires an individual authenticated investigation editor.'));
             return;
           }
           const execute=monB('Execute graph reference…',async()=>{
             if(!confirm('Create this cited Document and Unverified reference edge in the saved investigation graph?'))return;
             try{await settleWrites();await api(monPath('monitoring/promotion-proposals/'+encodeURIComponent(entry.id)+'/execute'),
               {method:'POST',body:JSON.stringify({expectedProjectVersion:view.projectVersion,confirmed:true})});
               await activateServerProject(activeProjectId);monTab='promotions';await monDraw();monSay('Approved evidence reference added to the graph.')}
             catch(err){monSay('Execution refused: '+err.message)}
           },'primary');
           details.append(execute);
         }catch(err){details.replaceChildren(monE('small','atlas-mon-error','Preview unavailable: '+err.message))}
       }));
       left.append(details);
     }
     row.append(left,actions);holder.append(row);
   }
 }catch(err){holder.append(monE('p','atlas-mon-error','Promotion list unavailable: '+err.message))}
}
async function monDrawHistory(){const toolbar=monE('div','atlas-mon-toolbar');const [w,select]=monSelect('Monitor',monData.monitors.map(m=>[m.id,(project.nodes.find(n=>n.id===m.entityId)?.label||m.entityId)+' · '+m.kind]));if(monHistoryId)select.value=monHistoryId;else monHistoryId=select.value;select.onchange=()=>{monHistoryId=select.value;void monDraw()};toolbar.append(w);monBody.append(toolbar);
 if(!monHistoryId){monBody.append(monE('p','atlas-mon-empty','Create a monitor to see historical checks.'));return}try{const id=monHistoryId;const rows=await api(monPath('monitors/'+encodeURIComponent(id)+'/history'));if(monTab!=='history'||monHistoryId!==id)return;if(!rows.length)monBody.append(monE('p','atlas-mon-empty','No checks yet. Run the first check to record a baseline.'));
 for(const entry of rows){const box=monE('div','atlas-mon-row'),left=monE('div');left.append(monE('strong','',`${entry.status.toUpperCase()} · ${entry.checkedAt}`));if(entry.error)left.append(monE('small','atlas-mon-error',entry.error));else if(entry.status==='changed')left.append(monE('pre','atlas-mon-diff',JSON.stringify(entry.change,null,2)));else left.append(monE('small','',entry.baseline?'First successful observation — baseline stored':'No provider record changes observed'));
 if(entry.sourceUrl){try{const url=new URL(entry.sourceUrl);if(url.protocol==='https:'){const link=monE('a','','Provider source ↗');link.href=url.href;link.rel='noopener noreferrer';link.target='_blank';left.append(link)}}catch{}}box.append(left);monBody.append(box)}
 }catch(err){monBody.append(monE('p','atlas-mon-error',err.message))}
}
opsMenu('Monitoring', [['Intelligence dashboard',()=>void monOpen('dashboard'),''],['Operations & trends',()=>void monOpen('operations'),''],['Policies & digests',()=>void monOpen('digests'),''],['Research monitors',()=>void monOpen('monitors'),''],['Change notifications',()=>void monOpen('notifications'),''],['Check history',()=>void monOpen('history'),''],['Graph promotions',()=>void monOpen('promotions'),'']]);
const monExecuteOriginal=opsExecute;
opsExecute=async function(raw){const parts=opsTokens(String(raw||'').trim());if((parts[0]||'').toLowerCase()!=='monitor')return monExecuteOriginal(raw);opsPrint('atlas > '+raw,'prompt');const cmd=(parts[1]||'open').toLowerCase();if(['open','list','dashboard','operations','notifications','history','promotions','digests'].includes(cmd)){await monOpen(cmd==='notifications'?'notifications':cmd==='operations'?'operations':cmd==='digests'?'digests':cmd==='history'?'history':cmd==='promotions'?'promotions':cmd==='list'?'monitors':'dashboard');opsPrint('Monitoring workspace opened.');return}opsPrint('Usage: monitor dashboard | operations | list | notifications | history | promotions | digests','error')};
opsCompletions.push('monitor dashboard','monitor operations','monitor open','monitor list','monitor notifications','monitor history','monitor digests');

// BEGIN Atlas v0.34.5 cross-source UI compatibility integration
// Atlas v0.34.5: read-only cross-provider review of SAVED graph evidence.
// Uses the existing authenticated investigation/correlations route; never
// calls providers, purchases credits, saves graph changes or auto-imports.
const crossSourceBackdrop=make('div','atlas-social-backdrop');
crossSourceBackdrop.hidden=true;
const crossSourceDialog=make('section','atlas-social-dialog');
crossSourceDialog.setAttribute('role','dialog');crossSourceDialog.setAttribute('aria-modal','true');
crossSourceDialog.setAttribute('aria-labelledby','atlasCrossTitle');
const crossSourceTitle=make('h2','','Cross-source intelligence');crossSourceTitle.id='atlasCrossTitle';
const crossSourceDescription=make('p','fineprint','Review saved relationship provenance and possible claim tensions. Multiple provider reports do not prove independent corroboration. Unsaved lookup results are excluded.');
const crossSourceClose=make('button','button','Close');crossSourceClose.type='button';
const crossSourceBody=make('div','');crossSourceBody.style.maxHeight='64vh';crossSourceBody.style.overflowY='auto';
crossSourceDialog.append(crossSourceTitle,crossSourceDescription,crossSourceClose,crossSourceBody);
crossSourceBackdrop.append(crossSourceDialog);document.body.append(crossSourceBackdrop);
let atlasCrossRequestSequence=0;
function atlasCrossClose(){atlasCrossRequestSequence++;crossSourceBackdrop.hidden=true;crossSourceBody.replaceChildren()}
crossSourceClose.onclick=atlasCrossClose;
crossSourceBackdrop.addEventListener('pointerdown',ev=>{if(ev.target===crossSourceBackdrop)atlasCrossClose()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&!crossSourceBackdrop.hidden){atlasCrossClose();ev.stopImmediatePropagation()}},true);
function atlasCrossUrl(url){
 try{const u=new URL(url);if(['https:','http:'].includes(u.protocol)&&u.hostname&&!u.username&&!u.password)return u.href}catch{}return '';
}
async function atlasCrossOpen(nodeId=''){
 const requestSequence=++atlasCrossRequestSequence;
 crossSourceBackdrop.hidden=false;crossSourceTitle.textContent='Cross-source intelligence';
 crossSourceBody.replaceChildren(make('p','fineprint','Loading saved evidence profiles…'));crossSourceClose.focus();
 const caseId=activeProjectId;
 if(!caseId){crossSourceBody.replaceChildren(make('p','fineprint','Open an investigation before reviewing source intelligence.'));return}
 try{
  const result=await api('/api/projects/'+encodeURIComponent(caseId)+'/investigation/correlations');
  if(crossSourceBackdrop.hidden||caseId!==activeProjectId||requestSequence!==atlasCrossRequestSequence)return;
  const intel=result?.sourceIntelligence;
  if(!intel||!Array.isArray(intel.profiles))throw Error('Cross-source profiles are unavailable in this Atlas version');
  const all=intel.profiles;
  const rows=nodeId?all.filter(p=>p.source?.id===nodeId||p.target?.id===nodeId):all;
  const meta=intel.summary||{};
  crossSourceTitle.textContent=nodeId?'Cross-source · selected entity':'Cross-source intelligence';
  crossSourceBody.replaceChildren(make('p','fineprint',`${meta.savedAssertionsExamined||0} saved assertions · ${meta.relationshipProfiles||0} relationship profiles · ${meta.multiProviderProfiles||0} multi-provider groups · ${meta.potentialClaimTensions||0} possible claim tensions`));
  if(intel.truncated)crossSourceBody.append(make('p','atlas-mon-error','Output is capped. This is not a complete audit of all records.'));
  if(!rows.length)crossSourceBody.append(make('p','fineprint','No saved relationship profiles for this selection. Import and review source-backed evidence first.'));
  for(const p of rows.slice(0,60)){
   const item=make('div','atlas-mon-row');item.style.marginBottom='12px';
   item.append(make('strong','',`${p.source?.label||'?'} → ${p.target?.label||'?'} · ${p.predicate||'relationship'}`));
   item.append(make('p','fineprint',`${p.assertionCount||0} saved assertions · ${p.providerCount||0} named providers · ${p.publisherDomainCount||0} source domains · ${p.referenceCount||0} distinct references`));
   if(p.providers?.length)item.append(make('p','fineprint','Reported by: '+p.providers.join(', ')));
   if(p.potentialClaimTension)item.append(make('p','atlas-mon-error','Potential explicit contradiction — review scope, times, and source claims.'));
   if(p.reusedReferenceCount)item.append(make('p','fineprint',`${p.reusedReferenceCount} repeated source reference(s) — not independent corroboration.`));
   if(p.missingReferenceCount)item.append(make('p','fineprint',`${p.missingReferenceCount} claim(s) without a usable source URL or citation.`));
   for(const assertion of (p.assertions||[]).slice(0,12)){
    const a=make('div','fineprint',`${assertion.label||''} · ${assertion.provider||'unspecified provider'} · ${assertion.observedAt||'date unknown'}`);
    const safe=atlasCrossUrl(assertion.sourceUrl);
    if(safe){const link=make('a','',' · Source ↗');link.href=safe;link.target='_blank';link.rel='noopener noreferrer';a.append(link)}
    if(assertion.citation)a.append(make('span','',' · '+assertion.citation));
    const view=make('button','button','View saved edge');view.type='button';
    view.onclick=()=>{atlasCrossClose();select('edge',assertion.id)};a.append(view);
    item.append(a);
   }
   if(p.assertionsTruncated)item.append(make('p','fineprint','Additional assertions omitted from this view.'));
   crossSourceBody.append(item);
  }
  if(rows.length>60)crossSourceBody.append(make('p','fineprint','Only the first 60 profiles are displayed.'));
  crossSourceBody.append(make('p','fineprint',intel.methodology||''));
 }catch(err){if(!crossSourceBackdrop.hidden&&requestSequence===atlasCrossRequestSequence)crossSourceBody.replaceChildren(make('p','atlas-mon-error',String(err.message||err)))}
}
opsMenu('Correlation', [['Cross-source intelligence',()=>void atlasCrossOpen(),'']]);
const crossSourcePreviousRenderDetails=renderDetails;
renderDetails=function(){
 crossSourcePreviousRenderDetails();
 const n=selected?.kind==='node'?project.nodes.find(item=>item.id===selected.id):null;
 if(!n)return;
 const btn=make('button','button','Cross-source profile');btn.type='button';
 btn.onclick=()=>void atlasCrossOpen(n.id);
 $('details').append(btn);
};
// END Atlas v0.34.5 cross-source UI compatibility integration

// BEGIN Atlas v0.35.5 scenario workbench
// v0.35.5: analyst-authored, evidence-bound conflict scenario workbench.
// Pure preview: never fetches providers, creates monitors, or writes the graph.
const atlasScenarioBackdrop = make('div', 'atlas-scenario-workspace');
atlasScenarioBackdrop.hidden = true;
const atlasScenarioDialog = make('section', 'atlas-social-dialog');
atlasScenarioDialog.setAttribute('role', 'dialog');
atlasScenarioDialog.setAttribute('aria-modal', 'true');
atlasScenarioDialog.setAttribute('aria-label', 'Conflict scenario workbench');
const atlasScenarioHeading = make('h2', '', 'Conflict systems & scenarios');
const atlasScenarioInfo = make('p', 'fineprint', 'Build competing hypotheses from saved graph assertions. These are analyst scenarios, not forecasts. The preview is read-only and is not automatically saved.');
const atlasScenarioCloseButton = make('button', 'button', 'Back to graph');
atlasScenarioCloseButton.type = 'button';
const atlasScenarioContent = make('div', '');
atlasScenarioDialog.append(atlasScenarioHeading, atlasScenarioInfo, atlasScenarioCloseButton, atlasScenarioContent);
atlasScenarioBackdrop.append(atlasScenarioDialog);
document.body.append(atlasScenarioBackdrop);
let atlasScenarioRequestSeq = 0;
let atlasScenarioCase = '';
let atlasScenarioLastPreview = null;
const atlasScenarioApp=document.querySelector('.app');
let atlasScenarioReturnFocus=null;
let atlasScenarioDirty=()=>false;
let atlasScenarioAfterBack=null;
let atlasScenarioReturning=false;
function atlasScenarioHistoryState(caseId){
 return {...history.state, atlasScenarioCaseId:caseId};
}
function atlasScenarioMayLeave(){
 return !atlasScenarioDirty()||window.confirm('Discard unsaved scenario edits and return to the graph?');
}
function atlasScenarioBeforeUnload(event){
 if(atlasScenarioDirty()){event.preventDefault();event.returnValue='';}
}
function atlasScenarioDismiss(){
 atlasScenarioRequestSeq++;
 atlasScenarioBackdrop.hidden=true;
 atlasScenarioContent.replaceChildren();
 atlasScenarioApp.inert=false;
 window.removeEventListener('beforeunload',atlasScenarioBeforeUnload);
 atlasScenarioDirty=()=>false;
 atlasScenarioReturnFocus?.focus();
 atlasScenarioReturnFocus=null;
}
function atlasScenarioClose(afterBack=null){
 if(atlasScenarioReturning||!atlasScenarioMayLeave())return;
 if(history.state?.atlasScenarioCaseId===activeProjectId){
  atlasScenarioReturning=true;atlasScenarioAfterBack=afterBack;history.back();
 }else{
  atlasScenarioDismiss();afterBack?.();
 }
}
function atlasScenarioLeaveForCase(){
 if(atlasScenarioBackdrop.hidden)return true;
 if(!atlasScenarioMayLeave())return false;
 history.replaceState(atlasScenarioHistoryState(null),'');
 atlasScenarioDismiss();
 return true;
}
atlasScenarioCloseButton.onclick=()=>atlasScenarioClose();
if(history.state?.atlasScenarioCaseId)history.replaceState(atlasScenarioHistoryState(null),'');
window.addEventListener('popstate',event=>{
 const target=event.state?.atlasScenarioCaseId;
 if(!atlasScenarioBackdrop.hidden){
  if(target===activeProjectId)return;
  if(!atlasScenarioReturning&&!atlasScenarioMayLeave()){
   history.pushState(atlasScenarioHistoryState(activeProjectId),'');
   return;
  }
  const afterBack=atlasScenarioAfterBack;
  atlasScenarioAfterBack=null;atlasScenarioReturning=false;
  atlasScenarioDismiss();afterBack?.();
 }else if(target&&target===activeProjectId&&serverReady){
  void atlasScenarioOpen(true);
 }
});
atlasScenarioBackdrop.addEventListener('keydown',event=>{
 if(event.key==='Escape'){event.preventDefault();event.stopPropagation();atlasScenarioClose();}
});
function atlasScenarioSafeUrl(candidate){
 try {const u=new URL(candidate);return u.protocol==='https:' && u.hostname && !u.username && !u.password ? u.href : '';}catch{return '';}
}
function atlasScenarioTemplate(version){
 return {
  title:'Regional security outlook', scope:'Specify the actors, geography and time period under assessment',
  horizon:'Next 90 days', expectedProjectVersion:version,
  drivers:[{id:'driver_security',title:'Security environment',mechanism:'Describe how the observed security environment could affect the alternatives; this is an analyst hypothesis.',direction:'uncertain',evidenceEdgeIds:[]}],
  causalLinks:[], evidenceDomains:[], evidenceLinks:[],
  alternatives:[
   {id:'baseline',title:'Baseline continuation',mechanism:'Describe conditions under which the current situation could continue and explain alternative mechanisms.',supportingEdgeIds:[],challengingEdgeIds:[],indicators:[{title:'Baseline warning indicator',observableSignal:'Specify what observable change would challenge this scenario.',expectedDirection:'change',evidenceEdgeIds:[]}]},
   {id:'change',title:'Material change',mechanism:'Describe a distinct plausible pathway and explain what developments could enable it.',supportingEdgeIds:[],challengingEdgeIds:[],indicators:[{title:'Change warning indicator',observableSignal:'Specify a measurable development that would increase the plausibility of this scenario.',expectedDirection:'increase',evidenceEdgeIds:[]}]}
  ]
 };
}
function atlasScenarioLink(parent, edge){
 const block=make('div','fineprint',`${edge.sourceNode?.label||'Entity'} → ${edge.targetNode?.label||'Entity'} · ${edge.relationship||'Relationship'} · ${edge.provider||'source unspecified'} · ${edge.confidence||'confidence unstated'}`);
 if(edge.observedAt)block.append(make('small','', 'Observed: '+edge.observedAt));
 if(edge.analystDomain){
  const domain=edge.analystDomain;
  block.append(make('p','fineprint',`Analyst domain: ${domain.domain} · effective ${domain.effectiveFrom||'unspecified'} to ${domain.effectiveTo||'unspecified'} · ${domain.rationale}`));
 }
 if(edge.hasReference && edge.sourceUrl){const link=make('a','',' Source ↗');link.href=atlasScenarioSafeUrl(edge.sourceUrl);link.rel='noopener noreferrer';link.target='_blank';block.append(link);}
 const nav=make('button','button','View edge');nav.type='button';nav.onclick=()=>atlasScenarioClose(()=>select('edge',edge.edgeId));block.append(nav);
 parent.append(block);
}
async function atlasScenarioOpen(fromHistory=false){
 if(!atlasScenarioBackdrop.hidden)return;
 const id=activeProjectId;
 if(!id||!serverReady){toast('Open a saved investigation first.');return;}
 const current=++atlasScenarioRequestSeq;
 atlasScenarioReturnFocus=document.activeElement;
 if(!fromHistory)history.pushState(atlasScenarioHistoryState(id),'');
 atlasScenarioApp.inert=true;
 window.addEventListener('beforeunload',atlasScenarioBeforeUnload);
 atlasScenarioBackdrop.hidden=false;
 atlasScenarioContent.replaceChildren(make('p','fineprint','Loading saved investigation evidence…'));
 atlasScenarioCloseButton.focus();
 try {
  await settleWrites();
  if(atlasScenarioBackdrop.hidden||current!==atlasScenarioRequestSeq||activeProjectId!==id)return;
  const evidence=await api('/api/projects/'+encodeURIComponent(id)+'/scenarios/evidence');
  if(atlasScenarioBackdrop.hidden || current!==atlasScenarioRequestSeq || activeProjectId!==id)return;
  atlasScenarioCase=id;atlasScenarioLastPreview=null;
  const message=make('p','fineprint',`Investigation revision ${evidence.projectVersion} · ${evidence.edges.length} available saved assertions. Links and causal mechanisms are hypotheses, not verified conclusions.`);
  const editor=make('textarea','');editor.rows=17;editor.spellcheck=false;editor.style.width='100%';editor.style.fontFamily='ui-monospace, monospace';editor.setAttribute('aria-label','Scenario plan JSON');
  editor.value=JSON.stringify(atlasScenarioTemplate(evidence.projectVersion),null,2);
  editor.addEventListener('input',()=>{invalidate();renderCrossDomainDraft();});
  const actions=make('div','atlas-mon-toolbar');
  const draftsPath='/api/projects/'+encodeURIComponent(id)+'/scenarios/drafts';
  const [draftWrap,draftSelect]=monSelect('Saved scenario',[]);
  const openDraft=make('button','button','Open draft');
  const saveDraft=make('button','button','Save draft');
  const saveCopy=make('button','button','Save as new draft');
  const reviewRevision=make('button','button','Use current evidence revision');
  for(const button of [openDraft,saveDraft,saveCopy,reviewRevision])button.type='button';
  const draftStatus=make('p','fineprint');draftStatus.setAttribute('role','status');
  let loadedDraft=null,cleanDraft=editor.value,draftBusy=false;
  atlasScenarioDirty=()=>editor.value!==cleanDraft;
  const isCurrent=()=>!atlasScenarioBackdrop.hidden&&current===atlasScenarioRequestSeq&&activeProjectId===id;
  const draftToolbar=make('div','atlas-mon-toolbar');
  draftToolbar.append(draftWrap,openDraft,saveDraft,saveCopy,reviewRevision);
  openDraft.disabled=true;
  saveCopy.disabled=true;
  reviewRevision.hidden=true;
  const canWrite=atlasAccessMode!=='users'||(atlasAccessRole!=='viewer'&&
   projectPicker.selectedOptions[0]?.dataset.access!=='viewer');
  saveDraft.hidden=saveCopy.hidden=!canWrite;
  const status=make('p','fineprint','Edit the scenario plan, attach saved edge IDs, and preview. You can export the assessment as JSON.');
  const previewBtn=make('button','button primary','Preview alternatives');previewBtn.type='button';
  const exportBtn=make('button','button','Export assessment JSON');exportBtn.type='button';exportBtn.disabled=true;
  const output=make('div','');output.style.maxHeight='40vh';output.style.overflowY='auto';
  actions.append(previewBtn,exportBtn);
  atlasScenarioContent.replaceChildren(message,make('h3','','Scenario plan (editable JSON)'),draftToolbar,draftStatus,editor,actions,status,make('h3','','Saved evidence picker'),output);
  const evidenceList=make('div','');evidenceList.style.maxHeight='26vh';evidenceList.style.overflowY='auto';
  const explain=make('p','fineprint','Select an assertion to attach to one of the first two alternatives. Each reference remains attributed to the saved source; support does not mean the claim is verified.');
  atlasScenarioContent.append(explain,evidenceList);
  const crossDomain=make('section','');
  crossDomain.append(make('h3','','Cross-domain evidence hypotheses'),
   make('p','fineprint','Assign research domains to saved assertions, then explain a possible relationship between two domains for a named alternative. Changes apply to this draft.'));
  const domainForm=make('div','atlas-mon-toolbar');
  const edgeOptions=evidence.edges.map(edge=>[edge.edgeId,edge.edgeId+' · '+edge.relationship]);
  const [domainEdgeWrap,domainEdge]=monSelect('Assertion to classify',edgeOptions);
  const [domainWrap,domain]=monSelect('Research domain',Object.entries(evidence.researchDomains||{}));
  const domainReason=make('textarea','input');domainReason.setAttribute('aria-label','Domain rationale');domainReason.placeholder='Explain this research domain assignment';domainReason.maxLength=500;
  const fromDate=make('input','input');fromDate.type='date';fromDate.setAttribute('aria-label','Effective from');
  const toDate=make('input','input');toDate.type='date';toDate.setAttribute('aria-label','Effective to');
  const domainReasonWrap=make('label','');domainReasonWrap.append(make('span','','Domain rationale'),domainReason);
  const fromDateWrap=make('label','');fromDateWrap.append(make('span','','Effective from'),fromDate);
  const toDateWrap=make('label','');toDateWrap.append(make('span','','Effective to'),toDate);
  domainForm.append(domainEdgeWrap,domainWrap,domainReasonWrap,fromDateWrap,toDateWrap);
  const linkForm=make('div','atlas-mon-toolbar');
  const [fromWrap,fromEdge]=monSelect('From assertion',edgeOptions);
  const [toWrap,toEdge]=monSelect('To assertion',edgeOptions);
  const [altWrap,linkAlternative]=monSelect('Hypothesis alternative',[]);
  const [relationshipWrap,relationship]=monSelect('Evidence relationship',[
   ['context','Context'],['possible_influence','Possible influence'],['tension','Tension']]);
  const linkReason=make('textarea','input');linkReason.setAttribute('aria-label','Link rationale');linkReason.placeholder='Explain the relationship and its uncertainty';linkReason.maxLength=800;
  const linkReasonWrap=make('label','');linkReasonWrap.append(make('span','','Link rationale'),linkReason);
  linkForm.append(fromWrap,toWrap,altWrap,relationshipWrap,linkReasonWrap);
  const draftLinks=make('div','');
  let previousDraft=null;
  const undo=make('button','button','Undo draft change');undo.type='button';undo.disabled=true;
  function invalidate(){atlasScenarioLastPreview=null;exportBtn.disabled=true;output.replaceChildren();}
  function updateDraft(change){
   try{
    const draft=JSON.parse(editor.value);
    change(draft);
    previousDraft=editor.value;undo.disabled=false;
    editor.value=JSON.stringify(draft,null,2);invalidate();renderCrossDomainDraft();
    status.textContent='Scenario draft updated. Preview to review evidence and hypotheses.';
   }catch(err){status.textContent='Draft update failed: '+err.message;}
  }
  undo.onclick=()=>{
   if(previousDraft===null)return;
   editor.value=previousDraft;previousDraft=null;undo.disabled=true;
   invalidate();renderCrossDomainDraft();status.textContent='Draft change undone.';
  };
  const assign=make('button','button','Assign research domain');assign.type='button';
  assign.onclick=()=>updateDraft(draft=>{
   if(!domainEdge.value||domainReason.value.trim().length<10)throw Error('Select an assertion and explain its domain in at least 10 characters.');
   if(fromDate.value&&toDate.value&&toDate.value<fromDate.value)throw Error('Effective end date precedes the start date.');
   draft.evidenceDomains=(draft.evidenceDomains||[]).filter(item=>item.edgeId!==domainEdge.value);
   draft.evidenceDomains.push({edgeId:domainEdge.value,domain:domain.value,rationale:domainReason.value.trim(),
    effectiveFrom:fromDate.value||null,effectiveTo:toDate.value||null});
  });
  const addLink=make('button','button','Add evidence hypothesis');addLink.type='button';
  addLink.onclick=()=>updateDraft(draft=>{
   const assignments=draft.evidenceDomains||[];
   const source=assignments.find(item=>item.edgeId===fromEdge.value),target=assignments.find(item=>item.edgeId===toEdge.value);
   if(!source||!target||source.domain===target.domain)throw Error('Assign the two assertions to different research domains first.');
   if(!linkAlternative.value||linkReason.value.trim().length<12)throw Error('Choose an alternative and explain the hypothesis in at least 12 characters.');
   draft.evidenceLinks=draft.evidenceLinks||[];
   draft.evidenceLinks.push({alternativeId:linkAlternative.value,fromEdgeId:fromEdge.value,toEdgeId:toEdge.value,
    relationship:relationship.value,rationale:linkReason.value.trim()});
  });
  function renderCrossDomainDraft(){
   draftLinks.replaceChildren();
   try{
    const draft=JSON.parse(editor.value),selectedAlternative=linkAlternative.value;
    linkAlternative.replaceChildren();
    for(const alternative of draft.alternatives||[])linkAlternative.add(new Option(alternative.title,alternative.id));
    if([...linkAlternative.options].some(item=>item.value===selectedAlternative))linkAlternative.value=selectedAlternative;
    for(const item of draft.evidenceDomains||[]){
     const row=make('p','fineprint',item.edgeId+' · '+item.domain+' · '+item.rationale);
     const remove=make('button','button','Remove assignment and linked hypotheses');remove.type='button';
     remove.onclick=()=>updateDraft(plan=>{
      plan.evidenceDomains=plan.evidenceDomains.filter(value=>value.edgeId!==item.edgeId);
      plan.evidenceLinks=(plan.evidenceLinks||[]).filter(value=>value.fromEdgeId!==item.edgeId&&value.toEdgeId!==item.edgeId);
     });
     row.append(remove);draftLinks.append(row);
    }
    for(const [index,item] of (draft.evidenceLinks||[]).entries()){
     const row=make('p','fineprint',`${item.alternativeId}: ${item.fromEdgeId} → ${item.toEdgeId} · ${item.relationship} · ${item.rationale}`);
     const remove=make('button','button','Remove evidence hypothesis');remove.type='button';
     remove.onclick=()=>updateDraft(plan=>{plan.evidenceLinks.splice(index,1);});
     row.append(remove);draftLinks.append(row);
    }
   }catch{draftLinks.append(make('p','fineprint','Fix the scenario plan JSON to update the domain controls.'));}
  }
  function showDraftRevision(){
   reviewRevision.hidden=!loadedDraft||loadedDraft.projectVersion===evidence.projectVersion;
  }
  async function reloadDraftList(selectedId){
   const result=await api(draftsPath);
   if(!isCurrent())return;
   draftSelect.replaceChildren();
   for(const draft of result.drafts)draftSelect.add(new Option(draft.title+' · revision '+draft.revision,draft.id));
   if(selectedId)draftSelect.value=selectedId;
   if(result.truncated)draftStatus.textContent+=' Showing the 100 most recently updated drafts.';
  }
  async function withDraftAction(action){
   if(draftBusy)return;
   draftBusy=true;openDraft.disabled=saveDraft.disabled=saveCopy.disabled=reviewRevision.disabled=true;
   try{await action();}
   catch(err){if(isCurrent())draftStatus.textContent=err.message;}
   finally{
    if(isCurrent()){
     draftBusy=false;openDraft.disabled=!draftSelect.value;
     saveDraft.disabled=false;saveCopy.disabled=!loadedDraft;reviewRevision.disabled=false;
    }
   }
  }
  openDraft.onclick=()=>void withDraftAction(async()=>{
   if(editor.value!==cleanDraft&&!window.confirm('Discard unsaved edits and open the selected draft?'))return;
   const before=editor.value;
   const draft=await api(draftsPath+'/'+encodeURIComponent(draftSelect.value));
   if(!isCurrent())return;
   if(editor.value!==before)throw Error('The editor changed while opening the draft. Open it again when ready.');
   loadedDraft=draft;cleanDraft=editor.value=JSON.stringify(draft.plan,null,2);
   previousDraft=null;undo.disabled=true;invalidate();renderCrossDomainDraft();showDraftRevision();
   draftStatus.textContent='Opened '+draft.title+' · revision '+draft.revision+'.'+
    (reviewRevision.hidden?'':' The investigation changed since this draft was saved. Review its cited evidence before updating the revision.');
  });
  async function saveScenarioDraft(asCopy){
   const submitted=editor.value;
   const plan=JSON.parse(submitted);
   const target=asCopy?null:loadedDraft;
   const url=target?draftsPath+'/'+encodeURIComponent(target.id):draftsPath;
   const body=target?{expectedRevision:target.revision,plan}:plan;
   const saved=await api(url,{method:target?'PUT':'POST',body:JSON.stringify(body)});
   if(!isCurrent())return;
   loadedDraft=saved;cleanDraft=submitted;showDraftRevision();
   draftStatus.textContent='Saved '+saved.title+' · revision '+saved.revision+'.'+
    (editor.value===submitted?'':' The editor contains newer unsaved changes.');
   await reloadDraftList(saved.id);
  }
  saveDraft.onclick=()=>void withDraftAction(()=>saveScenarioDraft(false));
  saveCopy.onclick=()=>void withDraftAction(()=>saveScenarioDraft(true));
  reviewRevision.onclick=()=>updateDraft(plan=>{
   plan.expectedProjectVersion=evidence.projectVersion;
  });
  void withDraftAction(()=>reloadDraftList(null));
  domainForm.append(assign);linkForm.append(addLink);
  crossDomain.append(domainForm,linkForm,undo,draftLinks);
  atlasScenarioContent.append(crossDomain);renderCrossDomainDraft();
  function attach(edgeId,index,field){
   try{
    const draft=JSON.parse(editor.value);
    const alternative=draft.alternatives?.[index];
    if(!alternative)throw Error('Alternative does not exist in the edited plan');
    alternative[field]=Array.isArray(alternative[field])?alternative[field]:[];
    if(!alternative[field].includes(edgeId))alternative[field].push(edgeId);
    const opposite=field==='supportingEdgeIds'?'challengingEdgeIds':'supportingEdgeIds';
    if(Array.isArray(alternative[opposite]))alternative[opposite]=alternative[opposite].filter(id=>id!==edgeId);
    previousDraft=editor.value;undo.disabled=false;
    editor.value=JSON.stringify(draft,null,2);invalidate();renderCrossDomainDraft();
    status.textContent='Attached saved assertion to '+alternative.title+'. Review the hypothesis text before preview.';
   }catch(e){status.textContent='Cannot attach: '+e.message;}
  }
  for(const edge of evidence.edges){
   const item=make('div','atlas-mon-row');item.style.marginBottom='5px';
   atlasScenarioLink(item,edge);
   const idline=make('small','fineprint','Edge ID: '+edge.edgeId);
   item.append(idline);
   for(const [index,title] of [[0,'A'],[1,'B']])for(const [field,verb] of [['supportingEdgeIds','Support'],['challengingEdgeIds','Challenge']]){
    const button=make('button','button',verb+' '+title);button.type='button';button.onclick=()=>attach(edge.edgeId,index,field);item.append(button);
   }
   evidenceList.append(item);
  }
  if(!evidence.edges.length)evidenceList.append(make('p','fineprint','No saved graph relationship assertions yet. You can still draft scenarios, but evidence coverage will be empty.'));
  if(evidence.truncated)evidenceList.append(make('p','atlas-mon-error','Only the first 250 saved assertions are available in this selector; not a complete evidence audit.'));
  async function preview(){
   let plan;
   try{plan=JSON.parse(editor.value);if(!plan||typeof plan!=='object')throw Error('Expected a scenario JSON object');}
   catch(e){status.textContent='Invalid JSON: '+e.message;return;}
   const submitted=editor.value;
   previewBtn.disabled=true;status.textContent='Reviewing selected saved evidence…';
   try{
    const result=await api('/api/projects/'+encodeURIComponent(id)+'/scenarios/preview', {method:'POST',body:JSON.stringify(plan)});
    if(atlasScenarioBackdrop.hidden||current!==atlasScenarioRequestSeq||activeProjectId!==id)return;
    if(editor.value!==submitted){status.textContent='The draft changed during preview. Preview it again.';return;}
    atlasScenarioLastPreview=result;exportBtn.disabled=false;
    status.textContent=`Preview ready · SHA-256 ${result.previewSha256.slice(0,18)}… · not a signed or saved report`;
    output.replaceChildren(make('p','fineprint',`${result.summary.alternativeCount} alternatives · ${result.summary.driverCount} drivers · ${result.summary.indicatorCount} signposts · ${result.summary.distinctSavedAssertions} cited assertions`));
    for(const notice of result.notices||[])output.append(make('p','atlas-mon-error',notice));
    for(const alt of result.alternatives||[]){
     const row=make('div','atlas-mon-row');row.style.marginBottom='8px';row.append(make('h4','',alt.title),make('p','',alt.mechanism));
     row.append(make('p','fineprint',`${alt.coverage.supporting} supporting · ${alt.coverage.challenging} challenging · ${alt.coverage.citedWithSource} cited-with-reference`));
     for(const edge of alt.supportingEvidence||[]){row.append(make('strong','','Supporting claim:'));atlasScenarioLink(row,edge);}
     for(const edge of alt.challengingEvidence||[]){row.append(make('strong','','Challenging claim:'));atlasScenarioLink(row,edge);}
     for(const [domain,coverage] of Object.entries(alt.domainCoverage||{})){
      if(coverage.supporting||coverage.challenging)row.append(make('p','fineprint',
       `${domain}: ${coverage.supporting} supporting · ${coverage.challenging} challenging assertions`));
     }
     for(const link of alt.crossDomainLinks||[]){
      const block=make('div','atlas-mon-row');
      block.append(make('strong','',`Analyst hypothesis · ${link.relationship}`),make('p','',link.rationale));
      atlasScenarioLink(block,link.fromEvidence);atlasScenarioLink(block,link.toEvidence);
      row.append(block);
     }
     for(const indicator of alt.indicators||[])row.append(make('p','fineprint',`Watch for: ${indicator.title} · ${indicator.observableSignal} · not evaluated`));
     output.append(row);
    }
    output.append(make('p','fineprint',result.methodology));
   }catch(e){if(current===atlasScenarioRequestSeq){output.replaceChildren();status.textContent='Scenario preview failed: '+e.message;}}
   finally{if(current===atlasScenarioRequestSeq)previewBtn.disabled=false;}
  }
  previewBtn.onclick=()=>void preview();
  exportBtn.onclick=()=>{
   if(!atlasScenarioLastPreview||atlasScenarioCase!==activeProjectId)return;
   const payload=JSON.stringify(atlasScenarioLastPreview,null,2);
   const blob=new Blob([payload],{type:'application/json'});
   const href=URL.createObjectURL(blob);const link=make('a','');link.href=href;
   link.download='atlas-scenario-'+id.slice(0,12)+'-'+atlasScenarioLastPreview.previewSha256.slice(0,10)+'.json';
   document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(href),1000);
  };
 } catch(e){if(current===atlasScenarioRequestSeq)atlasScenarioContent.replaceChildren(make('p','atlas-mon-error','Scenario workbench unavailable: '+e.message));}
}
opsMenu('Scenarios', [['Conflict scenario workbench',()=>void atlasScenarioOpen(),'']]);

// END Atlas v0.35.5 scenario workbench

const atlasWorkspace=$('canvaswrap').closest('.workspace');
atlasWorkspace.classList.add('atlas-graph-first');
atlasInspector.id='atlasSelectionDrawer';
atlasInspector.setAttribute('aria-label','Selection inspector');
const atlasInspectSelection=make('button','button','Inspect selection');
atlasInspectSelection.type='button';
atlasInspectSelection.setAttribute('aria-controls',atlasInspector.id);
atlasHud.append(atlasInspectSelection);
const atlasDrawerClose=make('button','button','Close inspector');
atlasDrawerClose.type='button';
const atlasDrawerList=make('div','atlas-drawer-list');
atlasInspector.prepend(atlasDrawerClose,atlasDrawerList);
let atlasDrawerSignature='',atlasDrawerDismissed=false,atlasDrawerCase=null;
function atlasCloseDrawer(){
 atlasDrawerDismissed=true;
 atlasSyncDrawer();
 atlasInspectSelection.focus({preventScroll:true});
}
atlasDrawerClose.onclick=atlasCloseDrawer;
atlasInspectSelection.onclick=()=>{
 atlasDrawerDismissed=false;
 atlasSyncDrawer();
 atlasDrawerClose.focus({preventScroll:true});
};
function atlasDrawerEdgeCenter(edge){
 const a=project.nodes.find(node=>node.id===edge.source);
 const b=project.nodes.find(node=>node.id===edge.target);
 return a&&b?{x:(a.x+b.x)/2,y:(a.y+b.y)/2}:null;
}
function atlasSyncDrawer(){
 opsPruneSelection();
 opsCount.textContent=`${opsSelected.size} selected`;
 const group=project.nodes.filter(node=>opsSelected.has(node.id));
 const item=selected&&(selected.kind==='node'?project.nodes:project.edges).find(row=>row.id===selected.id);
 const signature=JSON.stringify([group.map(node=>node.id),group.length>1?null:item?.id,group.length>1?null:selected?.kind]);
 const newCase=atlasDrawerCase!==activeProjectId;
 const newSelection=signature!==atlasDrawerSignature;
 if(newCase||newSelection)atlasDrawerDismissed=false;
 if(newCase){atlasDrawerCase=activeProjectId;atlasSummary.hidden=true;atlasSummaryButton.setAttribute('aria-expanded','false')}
 atlasDrawerSignature=signature;
 const wasHidden=atlasInspector.hidden;
 const available=Boolean(item||group.length);
 atlasNeighborsButton.hidden=selected?.kind!=='node';
 atlasClearButton.hidden=opsSelected.size===0&&!atlasPerfPinnedFocus&&!item;
 atlasDeleteSelected.hidden=opsSelected.size===0&&selected?.kind!=='node';
 atlasInspector.hidden=!available||atlasDrawerDismissed;
 atlasWorkspace.classList.toggle('atlas-drawer-open',!atlasInspector.hidden);
 atlasInspectSelection.hidden=!available||!atlasDrawerDismissed;
 atlasInspectSelection.setAttribute('aria-expanded',String(!atlasInspector.hidden));
 if(wasHidden&&!atlasInspector.hidden&&newSelection&&item){
  const center=selected.kind==='node'?item:atlasDrawerEdgeCenter(item);
  if(center){
   const bounds=canvas.getBoundingClientRect();
   const right=Math.max(36,bounds.width-36);
   const bottom=matchMedia('(max-width:850px)').matches
    ?Math.min(bounds.height-55,atlasInspector.getBoundingClientRect().top-bounds.top-30):bounds.height-55;
   const x=center.x*view.scale+view.x,y=center.y*view.scale+view.y;
   view.x+=Math.max(36,Math.min(right,x))-x;
   if(bottom>80)view.y+=Math.max(80,Math.min(bottom,y))-y;
  }
 }
 atlasDrawerList.hidden=group.length<2;
 atlasHero.hidden=atlasInspectorTabs.hidden=atlasRightCoverage.hidden=atlasRelatedActions.hidden=!item;
 if(!item)atlasResearchTools.hidden=true;
 if(group.length<2)return;
 const existing=[...atlasDrawerList.querySelectorAll('button')];
 const labels=group.map(node=>node.label+' · '+node.type);
 if(existing.length!==group.length||existing.some((button,i)=>button.dataset.id!==group[i].id||button.textContent!==labels[i])){
  atlasDrawerList.replaceChildren(make('strong','',group.length+' selected'));
  for(const [i,node] of group.entries()){
   const button=make('button','button',labels[i]);
   button.type='button';button.dataset.id=node.id;
   button.onclick=()=>select('node',node.id);
   atlasDrawerList.append(button);
  }
 }
 for(const button of atlasDrawerList.querySelectorAll('button')){
  button.setAttribute('aria-pressed',String(selected?.kind==='node'&&button.dataset.id===selected.id));
 }
}
const atlasGraphFirstRender=renderUI;
renderUI=function(){atlasGraphFirstRender();atlasSyncDrawer()};
// Reparent existing controls so handlers, shortcuts, and confirmations are shared.
atlasStageRight.prepend(opsControls);
atlasStageRight.append(intelLaunch);
$('zoomfit').setAttribute('aria-label','Fit graph');
$('fit').hidden=true;
atlasOverview.hidden=true;
const atlasDisplayMenu=opsMenuRefs.find(ref=>ref.button.textContent==='Display');
const atlasDisplayButton=make('button','button atlas-graph-display-trigger','Display');
atlasDisplayButton.type='button';
atlasDisplayButton.setAttribute('aria-label','Graph display');
atlasDisplayButton.setAttribute('aria-haspopup','menu');
atlasDisplayButton.setAttribute('aria-expanded','false');
atlasDisplayButton.onclick=()=>{
 const open=atlasDisplayMenu.popup.hidden;
 opsCloseMenus();
 if(!open)return;
 const rect=atlasDisplayButton.getBoundingClientRect();
 atlasDisplayMenu.popup.style.setProperty('--atlas-display-x',Math.max(4,Math.min(rect.left,innerWidth-220))+'px');
 atlasDisplayMenu.popup.style.setProperty('--atlas-display-y',rect.bottom+'px');
 atlasDisplayMenu.popup.classList.add('atlas-toolbar-display');
 atlasDisplayMenu.popup.hidden=false;
 atlasDisplayMenu.button.setAttribute('aria-expanded','true');
 atlasDisplayButton.setAttribute('aria-expanded','true');
 atlasDisplayMenu.popup.querySelector('[role=menuitem]')?.focus();
};
atlasStageRight.append(atlasDisplayButton);
new MutationObserver(()=>{
 if(atlasDisplayMenu.popup.hidden){
  const wasOpen=atlasDisplayButton.getAttribute('aria-expanded')==='true';
  atlasDisplayMenu.popup.classList.remove('atlas-toolbar-display');
  atlasDisplayButton.setAttribute('aria-expanded','false');
  if(wasOpen&&(document.activeElement===document.body||document.activeElement===atlasDisplayMenu.button))atlasDisplayButton.focus();
 }
}).observe(atlasDisplayMenu.popup,{attributes:true,attributeFilter:['hidden']});
atlasPerfToolbar.remove();
atlasHud.append(atlasPerfCounts,document.querySelector('.zoomtools'));
void initializeBackend();

new ResizeObserver(resize).observe($('canvaswrap'));renderUI();setTimeout(()=>{resize();fit()},20);
})();
