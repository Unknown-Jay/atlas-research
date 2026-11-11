// Atlas v0.23: viewport-aware graph drawing. Canvas visuals only; never modifies graph records.
// Pure, independently testable geometry primitives.
function atlasPerfBounds(view,stage,pad=0){
 const scale=Math.max(.001,view.scale);
 return {minX:(-view.x-pad)/scale,maxX:(stage.w-view.x+pad)/scale,
         minY:(-view.y-pad)/scale,maxY:(stage.h-view.y+pad)/scale};
}
function atlasPerfInBounds(n,b,pad=0){return n.x>=b.minX-pad&&n.x<=b.maxX+pad&&n.y>=b.minY-pad&&n.y<=b.maxY+pad}
function atlasPerfSegmentVisible(a,b,box,pad=0){
 const minX=Math.min(a.x,b.x),maxX=Math.max(a.x,b.x),minY=Math.min(a.y,b.y),maxY=Math.max(a.y,b.y);
 if(maxX<box.minX-pad||minX>box.maxX+pad||maxY<box.minY-pad||minY>box.maxY+pad)return false;
 // Liang-Barsky clipping: excludes long segments whose bounding rectangles overlap the view.
 const dx=b.x-a.x,dy=b.y-a.y,p=[-dx,dx,-dy,dy],q=[a.x-box.minX+pad,box.maxX+pad-a.x,a.y-box.minY+pad,box.maxY+pad-a.y];
 let t0=0,t1=1;for(let i=0;i<4;i++){
  if(Math.abs(p[i])<1e-12){if(q[i]<0)return false;continue}
  const t=q[i]/p[i];if(p[i]<0)t0=Math.max(t0,t);else t1=Math.min(t1,t);if(t0>t1)return false;
 }return true;
}
function atlasPerfGrid(nodes,cell=220){const buckets=new Map();
 for(const n of nodes){const key=Math.floor(n.x/cell)+':'+Math.floor(n.y/cell);let v=buckets.get(key);if(!v)buckets.set(key,v=[]);v.push(n)}
 return {cell,buckets};
}
function atlasPerfNearby(grid,x,y){let result=[],cx=Math.floor(x/grid.cell),cy=Math.floor(y/grid.cell);
 for(let ix=cx-1;ix<=cx+1;ix++)for(let iy=cy-1;iy<=cy+1;iy++)result.push(...(grid.buckets.get(ix+':'+iy)||[]));
 return result;
}
function atlasPerfLod(scale,mode,visible){if(mode==='performance')return 'dots';if(mode==='detail')return 'full';if(scale<.47)return 'dots';if(scale<.82||visible>340)return 'compact';return 'full'}
function atlasPerfQuadraticPoint(a,c,b,t){const k=1-t;return{x:k*k*a.x+2*k*t*c.x+t*t*b.x,y:k*k*a.y+2*k*t*c.y+t*t*b.y}}
function atlasPerfEdgeGeometry(a,b,offset){
 const start={x:a.x,y:a.y-12},end={x:b.x,y:b.y-12},dx=end.x-start.x,dy=end.y-start.y,d=Math.max(1,Math.hypot(dx,dy));
 const from={x:start.x+dx/d*31,y:start.y+dy/d*31},to={x:end.x-dx/d*31,y:end.y-dy/d*31};
 const control={x:(from.x+to.x)/2-dy/d*offset,y:(from.y+to.y)/2+dx/d*offset};return{from,to,control};
}
function atlasPerfHash(id){let h=2166136261;for(const ch of String(id)){h=Math.imul(h^ch.charCodeAt(0),16777619)}return h>>>0}
function atlasPerfSampleEdges(edges,limit,retainId=null){
 if(edges.length<=limit)return edges;
 // Stable ranking keeps the overview deterministic while panning/zooming.
 const sorted=edges.slice().sort((a,b)=>atlasPerfHash(a.edge.id)-atlasPerfHash(b.edge.id));
 const selected=retainId?edges.find(e=>e.edge.id===retainId):null;
 const result=sorted.slice(0,Math.max(1,limit));if(selected&&!result.includes(selected))result[result.length-1]=selected;
 return result;
}
function atlasPerfClaimRect(b,occupied,cell=88){
 const x0=Math.floor(b.x/cell),x1=Math.floor((b.x+b.w)/cell),y0=Math.floor(b.y/cell),y1=Math.floor((b.y+b.h)/cell);
 for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++)for(const other of occupied.get(x+':'+y)||[]){
  if(b.x<other.x+other.w&&b.x+b.w>other.x&&b.y<other.y+other.h&&b.y+b.h>other.y)return false;
 }
 for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++){const key=x+':'+y;let list=occupied.get(key);if(!list)occupied.set(key,list=[]);list.push(b)}return true;
}
// --- Browser integration: leave all project data, API calls and existing graph gestures intact. ---
const atlasPerfSettings={mode:'auto',focus:false,halos:true};
const atlasEdgeColors={Documented:'#52c9d6',Probable:'#bd9aed',Unverified:'#9daec0'};
let atlasHoveredEdge=null;
let atlasHoverFrame=null;
function atlasToggleGraphHalos(){
 atlasPerfSettings.halos=!atlasPerfSettings.halos;
 draw();
 toast(atlasPerfSettings.halos?'Graph halos on':'Graph halos off');
}
function atlasStrokeEdges(ctx,segments){
 ctx.beginPath();
 for(const g of segments){
  ctx.moveTo(g.from.x,g.from.y);
  ctx.quadraticCurveTo(g.control.x,g.control.y,g.to.x,g.to.y);
 }
 ctx.stroke();
}
// Hold the focused entity independently from transient edge/inspector selection.
// Only unchecking Focus selection, explicit Clear, or switching projects releases it.
let atlasPerfPinnedFocus=null;
const atlasPerfStats={renderedNodes:0,renderedEdges:0,eligibleEdges:0,totalNodes:0,totalEdges:0,detail:'full',frames:0,lastFrameMs:0,averageFrameMs:0};
let atlasPerfSpatial=atlasPerfGrid([]),atlasPerfEdgeHits=[];
let atlasPerfLastMini=0,atlasPerfMiniTimer=null,atlasPerfFrame=null;
const atlasPerfToolbar=document.createElement('div');atlasPerfToolbar.className='atlas-perf-toolbar';
const atlasPerfMode=document.createElement('select');atlasPerfMode.className='input atlas-perf-select';atlasPerfMode.id='atlasPerfMode';
for(const [key,title] of [['auto','Adaptive detail'],['detail','Detailed'],['performance','Overview (fast)']])atlasPerfMode.append(new Option(title,key));
atlasPerfMode.setAttribute('aria-label','Graph rendering detail');atlasPerfMode.onchange=()=>{atlasPerfSettings.mode=atlasPerfMode.value;draw()};
const atlasPerfFocusLabel=document.createElement('label');atlasPerfFocusLabel.className='atlas-perf-focus';
const atlasPerfFocusCheck=document.createElement('input');atlasPerfFocusCheck.type='checkbox';atlasPerfFocusCheck.id='atlasPerfFocus';
atlasPerfFocusCheck.onchange=()=>{
 atlasPerfSettings.focus=atlasPerfFocusCheck.checked;
 atlasPerfPinnedFocus=atlasPerfSettings.focus&&selected?.kind==='node'?selected.id:null;
 draw();
};
atlasPerfFocusLabel.append(atlasPerfFocusCheck,document.createTextNode(' Focus selection'));
const atlasPerfCounts=document.createElement('span');atlasPerfCounts.className='atlas-perf-counts';atlasPerfCounts.id='atlasPerfCounts';atlasPerfCounts.setAttribute('aria-live','off');
atlasPerfToolbar.append(atlasPerfMode,atlasPerfFocusLabel,atlasPerfCounts);$('canvaswrap').append(atlasPerfToolbar);
atlasRenderMinimap=function(){// Indexed minimap: avoid a node-array scan per edge.
 const r=atlasMiniCanvas.getBoundingClientRect(),w=Math.max(1,Math.round(r.width)),h=Math.max(1,Math.round(r.height));
 if(atlasMiniCanvas.width!==w||atlasMiniCanvas.height!==h){atlasMiniCanvas.width=w;atlasMiniCanvas.height=h}
 const c=atlasMiniContext;c.clearRect(0,0,w,h);c.fillStyle='#071522';c.fillRect(0,0,w,h);
 if(!project.nodes.length){atlasMiniMap=null;return}
 const lookup=new Map(project.nodes.map(n=>[n.id,n]));let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
 for(const n of project.nodes){minX=Math.min(minX,n.x);maxX=Math.max(maxX,n.x);minY=Math.min(minY,n.y);maxY=Math.max(maxY,n.y)}
 const pad=24,scale=Math.max(.001,Math.min((w-18)/Math.max(120,maxX-minX+pad*2),(h-36)/Math.max(120,maxY-minY+pad*2)));
 const ox=(w-(maxX-minX)*scale)/2-minX*scale,oy=(h-(maxY-minY)*scale)/2-minY*scale+8;atlasMiniMap={scale,ox,oy};
 c.lineWidth=.7;for(const edge of project.edges){const a=lookup.get(edge.source),b=lookup.get(edge.target);if(!a||!b)continue;c.strokeStyle=edge.confidence==='Unverified'?'#745764':'#375e70';c.beginPath();c.moveTo(a.x*scale+ox,a.y*scale+oy);c.lineTo(b.x*scale+ox,b.y*scale+oy);c.stroke()}
 for(const n of project.nodes){c.beginPath();c.arc(n.x*scale+ox,n.y*scale+oy,selected?.kind==='node'&&selected.id===n.id?3.5:1.65,0,Math.PI*2);c.fillStyle=selected?.kind==='node'&&selected.id===n.id?'#fff':TYPES[n.type]||'#62c4d1';c.fill()}
 const x=(-view.x/view.scale)*scale+ox,y=(-view.y/view.scale)*scale+oy;c.strokeStyle='#55dbd2';c.lineWidth=1;c.strokeRect(x,y,stage.w/view.scale*scale,stage.h/view.scale*scale);
};
function atlasPerfRefreshMini(){if(atlasPerfMiniTimer!==null)return;
 const elapsed=performance.now()-atlasPerfLastMini;
 if(elapsed>175){atlasPerfLastMini=performance.now();atlasRenderMinimap();return}
 atlasPerfMiniTimer=setTimeout(()=>{atlasPerfMiniTimer=null;atlasPerfLastMini=performance.now();atlasRenderMinimap()},175-elapsed);
}
function atlasPerfDrawFrame(){const frameStarted=performance.now();atlasPerfFrame=null;if(!ctx||!stage.w||!stage.h)return;
 ctx.clearRect(0,0,stage.w,stage.h);
 const all=project.nodes,edges=project.edges,scale=Math.max(.001,view.scale),box=atlasPerfBounds(view,stage,115*scale);
 const lookup=new Map(all.map(n=>[n.id,n]));atlasPerfSpatial=atlasPerfGrid(all);
 const degrees=new Map(all.map(n=>[n.id,0]));for(const e of edges)if(lookup.has(e.source)&&lookup.has(e.target)){degrees.set(e.source,(degrees.get(e.source)||0)+1);degrees.set(e.target,(degrees.get(e.target)||0)+1)}
 const visible=all.filter(n=>atlasPerfInBounds(n,box,100));const detail=atlasPerfLod(scale,atlasPerfSettings.mode,visible.length);
 atlasPerfStats.totalNodes=all.length;atlasPerfStats.totalEdges=edges.length;atlasPerfStats.renderedNodes=visible.length;atlasPerfStats.renderedEdges=0;atlasPerfStats.detail=detail;atlasPerfStats.frames++;
 const currentNode=selected?.kind==='node'&&lookup.has(selected.id)?selected.id:null;
 if(atlasPerfSettings.focus&&currentNode)atlasPerfPinnedFocus=currentNode;
 if(atlasPerfPinnedFocus&&!lookup.has(atlasPerfPinnedFocus))atlasPerfPinnedFocus=null;
 const selectedNode=atlasPerfSettings.focus?(atlasPerfPinnedFocus||currentNode):currentNode;
 const selectedEdge=selected?.kind==='edge'?selected.id:null;
 const neighborhood=new Set(selectedNode?[selectedNode]:[]);if(selectedNode)for(const e of edges){if(e.source===selectedNode)neighborhood.add(e.target);if(e.target===selectedNode)neighborhood.add(e.source)}
 const focus=atlasPerfSettings.focus&&!!selectedNode;
 ctx.save();ctx.translate(view.x,view.y);ctx.scale(scale,scale);
 // Grid density is capped in screen space at low zoom; node and edge details are adaptive.
 const dotStep=Math.max(42,42*Math.ceil(.65/scale));ctx.fillStyle='#3b4c6030';
 for(let x=Math.floor(box.minX/dotStep)*dotStep;x<box.maxX;x+=dotStep)for(let y=Math.floor(box.minY/dotStep)*dotStep;y<box.maxY;y+=dotStep){ctx.fillRect(x,y,1.3/scale,1.3/scale)}
 const graphHubs=graphHubGeometry(lookup,focus?visible.filter(node=>neighborhood.has(node.id)):visible);
 drawGraphHubBubbles(graphHubs,scale);
 const keyed=new Map();for(const e of edges){if(!lookup.has(e.source)||!lookup.has(e.target))continue;const pair=[e.source,e.target].sort().join('\u0000');let v=keyed.get(pair);if(!v)keyed.set(pair,v=[]);v.push(e.id)}
 const offsets=new Map();for(const ids of keyed.values()){for(let i=0;i<ids.length;i++)offsets.set(ids[i],Math.max(-70,Math.min(70,(i-(ids.length-1)/2)*27)))}
 const eligible=[];
 for(const e of edges){const a=lookup.get(e.source),b=lookup.get(e.target);if(!a||!b)continue;
  if(focus&&e.source!==selectedNode&&e.target!==selectedNode)continue;
  if(!atlasPerfSegmentVisible(a,b,box,85+Math.abs(offsets.get(e.id)||0)))continue;
  eligible.push({edge:e,geom:atlasPerfEdgeGeometry(a,b,offsets.get(e.id)||0)});
 }
 atlasPerfStats.eligibleEdges=eligible.length;
 const budget=(detail==='dots'&&!focus)?Math.max(200,Math.floor(stage.w*stage.h/1100)):
   (detail==='compact'&&!focus?Math.max(450,Math.floor(stage.w*stage.h/420)):Infinity);
 atlasPerfEdgeHits=Number.isFinite(budget)?atlasPerfSampleEdges(eligible,budget,selectedEdge):eligible;
 const idle=!selected&&!opsSelected.size;
 const edgeGroups=new Map();
 for(const {edge,geom} of atlasPerfEdgeHits){
  const kind=Object.hasOwn(atlasEdgeColors,edge.confidence)?edge.confidence:'Unverified';
  const emphasis=edge.id===selectedEdge?'selected':edge.id===atlasHoveredEdge?'hover':'base';
  const key=kind+':'+emphasis;
  if(!edgeGroups.has(key))edgeGroups.set(key,[]);
  edgeGroups.get(key).push(geom);
 }
 for(const [key,segments] of edgeGroups){
  const [kind,emphasis]=key.split(':');
  if(!atlasPerfSettings.halos||(!idle&&emphasis==='base'))continue;
  ctx.setLineDash(kind==='Unverified'?[5/scale,5/scale]:[]);
  ctx.strokeStyle='#77c5ff';
  ctx.globalAlpha=emphasis==='selected'?.35:emphasis==='hover'?.26:.13;
  ctx.lineWidth=(emphasis==='base'?3.5:6)/scale;
  atlasStrokeEdges(ctx,segments);
 }
 for(const emphasis of ['base','hover','selected']){
  for(const kind of Object.keys(atlasEdgeColors)){
   const segments=edgeGroups.get(kind+':'+emphasis);
   if(!segments)continue;
   ctx.setLineDash(kind==='Unverified'?[5/scale,5/scale]:[]);
   ctx.lineWidth=(emphasis==='selected'?2.6:emphasis==='hover'?2:1.35)/scale;
   ctx.globalAlpha=emphasis==='base'?(detail==='dots'?.68:.82):1;
   ctx.strokeStyle=emphasis==='selected'?'#ddf7ff':atlasEdgeColors[kind];
   atlasStrokeEdges(ctx,segments);
  }
 }
 ctx.setLineDash([]);ctx.globalAlpha=1;
 atlasPerfStats.renderedEdges=atlasPerfEdgeHits.length;
 const ordered=visible.slice().sort((a,b)=>((a.id===selectedNode?-1:0)-(b.id===selectedNode?-1:0))||(degrees.get(b.id)-degrees.get(a.id)));
 const occupied=new Map();
 for(const n of ordered){const chosen=n.id===selectedNode,linked=neighborhood.has(n.id),color=TYPES[n.type]||'#95b6c7';
  const muted=focus&&!linked,r=detail==='dots'&&!chosen?Math.max(3.1,5/scale):26+Math.min(16,Math.log2(1+(degrees.get(n.id)||0))*4)+(chosen?6:0);
  if(atlasPerfSettings.halos&&!muted&&!chosen){
   ctx.globalAlpha=.27;ctx.strokeStyle=color;ctx.lineWidth=4/scale;
   ctx.beginPath();ctx.arc(n.x,n.y-12,r+1/scale,0,Math.PI*2);ctx.stroke();
  }
  ctx.globalAlpha=muted?.15:1;ctx.beginPath();ctx.arc(n.x,n.y-12,r,0,Math.PI*2);ctx.fillStyle=chosen?'#10333e':'#09151c';ctx.fill();ctx.strokeStyle=chosen?'#c3f7fa':color;ctx.lineWidth=(chosen?2:detail==='dots'?1.2:1.3)/Math.max(.65,scale);ctx.stroke();
  if(chosen){ctx.save();ctx.shadowColor=color;ctx.shadowBlur=18/scale;ctx.beginPath();ctx.arc(n.x,n.y-12,r+1,0,Math.PI*2);ctx.stroke();ctx.restore()}
  if(detail!=='dots'||chosen){ctx.strokeStyle=color;ctx.fillStyle=color;atlasDrawIcon(n.type,n.x,n.y-12)}
  if(detail==='dots'&&!chosen||muted)continue;
  if(detail==='compact'&&!chosen&&(degrees.get(n.id)||0)<3&&!opsSelected.has(n.id))continue;
  const name=n.label.length>32?n.label.slice(0,30)+'…':n.label;
  ctx.font=(chosen?'650 ':'550 ')+'13px system-ui';let trimmed=name;while(ctx.measureText(trimmed).width>167&&trimmed.length>1)trimmed=trimmed.slice(0,-1);if(trimmed!==name)trimmed+='…';
  const width=Math.max(85,Math.min(195,ctx.measureText(trimmed).width+22)),labelY=n.y+18+(r-26);
  const rect={x:(n.x-width/2)*scale+view.x,y:labelY*scale+view.y,w:width*scale,h:27*scale};
  if(!atlasPerfClaimRect(rect,occupied)&&!chosen)continue;
  roundRect(n.x-width/2,labelY,width,27,3);ctx.fillStyle='#0b1217f5';ctx.fill();ctx.strokeStyle=chosen?color:'#344954';ctx.lineWidth=.8/scale;ctx.stroke();ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#e4edf2';ctx.fillText(trimmed,n.x,labelY+14);
  if(detail==='full'){ctx.font='700 10px ui-monospace,monospace';const badge=n.type.toUpperCase(),bw=ctx.measureText(badge).width+18;
   roundRect(n.x-bw/2,labelY+31,bw,16,3);ctx.fillStyle='#080e13';ctx.fill();ctx.strokeStyle='#304750';ctx.stroke();ctx.fillStyle='#9cb7c3';ctx.fillText(badge,n.x,labelY+39)}
 }ctx.globalAlpha=1;
 // Selected edge labels remain visible at any zoom. Ordinary edges have no labels in overview mode.
 for(const hit of atlasPerfEdgeHits){const e=hit.edge,chosen=e.id===selectedEdge;
  if(!chosen&&(detail!=='full'||atlasPerfEdgeHits.length>65))continue;
  const p=atlasPerfQuadraticPoint(hit.geom.from,hit.geom.control,hit.geom.to,.5);
  let txt=e.label.length>23?e.label.slice(0,21)+'…':e.label;
  ctx.font='11px system-ui';const tw=ctx.measureText(txt).width+15,rect={x:(p.x-tw/2)*scale+view.x,y:(p.y-11)*scale+view.y,w:tw*scale,h:22*scale};
  if(!atlasPerfClaimRect(rect,occupied)&&!chosen)continue;
  roundRect(p.x-tw/2,p.y-11,tw,22,3);ctx.fillStyle=chosen?'#12343c':'#091219';ctx.fill();ctx.strokeStyle=chosen?'#a5f6fa':'#344b57';ctx.lineWidth=.8/scale;ctx.stroke();ctx.fillStyle=chosen?'#fff':'#b2cbd0';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(txt,p.x,p.y);
 }
 drawGraphHubLabels(graphHubs,scale);
 ctx.restore();
 // Existing group-selection and rectangle-selection overlays remain compatible.
 if(opsSelected.size){ctx.save();ctx.translate(view.x,view.y);ctx.scale(scale,scale);
  for(const n of visible)if(opsSelected.has(n.id)){ctx.strokeStyle='#70f1fc';ctx.lineWidth=1.6/scale;ctx.setLineDash([5/scale,4/scale]);ctx.beginPath();ctx.arc(n.x,n.y-12,43,0,Math.PI*2);ctx.stroke()}ctx.restore()}
 if(opsGesture?.kind==='marquee'){const a=opsGesture.start,b=opsGesture.last;ctx.save();ctx.strokeStyle='#5de9f5';ctx.fillStyle='#37dff017';ctx.lineWidth=1.5;ctx.setLineDash([6,4]);ctx.fillRect(Math.min(a.x,b.x),Math.min(a.y,b.y),Math.abs(a.x-b.x),Math.abs(a.y-b.y));ctx.strokeRect(Math.min(a.x,b.x),Math.min(a.y,b.y),Math.abs(a.x-b.x),Math.abs(a.y-b.y));ctx.restore()}
 const picked=selectedNode?lookup.get(selectedNode)?.label:selectedEdge?edges.find(e=>e.id===selectedEdge)?.label:null;
 $('atlasHudStatus').textContent=`${picked||'NETWORK'} · ${Math.round(scale*100)}% ZOOM`;
 atlasPerfCounts.textContent=`${visible.length.toLocaleString()} / ${all.length.toLocaleString()} nodes · ${atlasPerfEdgeHits.length.toLocaleString()} / ${eligible.length.toLocaleString()} visible links · ${detail}${focus?' · neighbor focus':''}`;atlasPerfCounts.title=atlasPerfEdgeHits.length<eligible.length?'Overview samples on-screen links to reduce clutter; zoom in or choose Detailed to see all links. No data is removed.':'All links in the current viewport are rendered.';
 atlasPerfRefreshMini();
 atlasPerfStats.lastFrameMs=Math.round((performance.now()-frameStarted)*100)/100;
 atlasPerfStats.averageFrameMs=Math.round((atlasPerfStats.averageFrameMs*(atlasPerfStats.frames-1)+atlasPerfStats.lastFrameMs)/atlasPerfStats.frames*100)/100;
}
// RequestAnimationFrame coalesces pointer and wheel events into one paint per browser frame.
draw=function(){if(atlasPerfFrame!==null)return;atlasPerfFrame=requestAnimationFrame(atlasPerfDrawFrame)};
nodeAt=function(p){const w=world(p);let found=null,rank=Infinity;
 for(const n of atlasPerfNearby(atlasPerfSpatial,w.x,w.y)){
  const dx=w.x-n.x,dy=w.y-(n.y-12),overview=atlasPerfStats.detail==='dots';
  // The old 198x162 hit rectangle selected nearby nodes when users clicked
  // empty canvas, making Focus selection seem impossible to dismiss.
  const dotRadius=Math.max(15,Math.min(80,14/Math.max(ATLAS_MIN_ZOOM,view.scale)));
  const circleHit=overview?(Math.abs(dx)<=dotRadius&&Math.abs(dy)<=dotRadius):Math.hypot(dx,dy)<=49;
  const labelHit=!overview&&Math.abs(dx)<=96&&w.y>=n.y+18&&w.y<=n.y+77;
  if(!circleHit&&!labelHit)continue;
  const score=Math.hypot(dx,dy);if(score<rank){rank=score;found=n}
 }
 return found;
};
edgeAt=function(p){const w=world(p),threshold=12/Math.max(.25,view.scale);let best=null,min=Infinity;
 for(const h of atlasPerfEdgeHits){const {from,to,control}=h.geom;
  if(w.x<Math.min(from.x,to.x,control.x)-threshold||w.x>Math.max(from.x,to.x,control.x)+threshold||w.y<Math.min(from.y,to.y,control.y)-threshold||w.y>Math.max(from.y,to.y,control.y)+threshold)continue;
  let prev=from;for(let i=1;i<=8;i++){const next=atlasPerfQuadraticPoint(from,control,to,i/8),d=segDist(w,prev,next);if(d<min){min=d;best=h.edge}prev=next}
 }return min<threshold?best:null;
};
window.atlasGraphPerformance=Object.freeze({stats:()=>({...atlasPerfStats}),setMode:mode=>{if(!['auto','detail','performance'].includes(mode))return false;atlasPerfMode.value=mode;atlasPerfMode.dispatchEvent(new Event('change'));return true}});

// Reuse the visible-edge hit test and coalesce pointer events into one redraw.
canvas.addEventListener('pointermove',event=>{
 if(event.pointerType==='touch'||event.buttons||atlasHoverFrame!==null)return;
 atlasHoverFrame=requestAnimationFrame(()=>{
  atlasHoverFrame=null;
  const p=point(event);
  const hit=nodeAt(p)?null:edgeAt(p)?.id||null;
  if(hit!==atlasHoveredEdge){atlasHoveredEdge=hit;draw()}
 });
});
function atlasClearEdgeHover(){
 if(atlasHoverFrame!==null){cancelAnimationFrame(atlasHoverFrame);atlasHoverFrame=null}
 if(atlasHoveredEdge!==null){atlasHoveredEdge=null;draw()}
}
canvas.addEventListener('pointerleave',atlasClearEdgeHover);
canvas.addEventListener('pointerdown',atlasClearEdgeHover);
