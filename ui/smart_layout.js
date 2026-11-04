// v0.18 / Bounded deterministic graph layouts. Does not modify graph metadata.
const atlasSmartColors={Person:'#65c8dd',Organization:'#a894d9',Domain:'#45d6b5',Website:'#72aaf0',
 'IP Address':'#eab67f',Email:'#e094b9',Phone:'#dcaa77',Username:'#bf94e3',
 Document:'#b8c4d4',Place:'#78bc97',Event:'#e49692',Dataset:'#54b7c6'};
Object.assign(TYPES,atlasSmartColors);
for(const [key,label] of [['mindmap','Mind map (connections)'],['web','Web (force + spacing)'],['community','Connected islands']]){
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
function atlasSmartPlan(nodes,edges,mode){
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
atlasArrange=function(mode){if(!['web','mindmap','community'].includes(mode))return atlasPreviousArrange(mode);
 if(!project.nodes.length)return;
 if(project.nodes.length>1500){toast('Smart layouts support up to 1,500 entities');return}
 const before=new Map(project.nodes.map(n=>[n.id,{x:n.x,y:n.y}]));
 const planned=atlasSmartPlan(project.nodes,project.edges,mode);
 for(const n of project.nodes){const p=planned.get(n.id);if(p){n.x=p.x;n.y=p.y}}
 opsSaveMove(before);fit();toast((mode==='web'?'Web':mode==='mindmap'?'Mind map':'Connected islands')+' layout saved. Use Undo to restore previous positions.');
};
const smartGraphMenu=opsMenuRefs.find(x=>x.button.textContent==='Graph');
if(smartGraphMenu)for(const [mode,label] of [['web','Web: force + overlap reduction'],['mindmap','Mind map: connections'],['community','Connected islands']]){
 const b=document.createElement('button');b.type='button';b.className='atlas-menu-item';b.textContent=label;b.onclick=()=>{opsCloseMenus();if(confirm(`Apply ${label} layout? Changes can be undone.`))atlasArrange(mode)};smartGraphMenu.popup.append(b)
}
const smartPrevExecute=opsExecute;
opsExecute=async function(raw){const args=opsTokens(String(raw||'').trim());if(args[0]==='graph'&&args[1]==='layout'&&['web','mindmap','community'].includes(args[2])){
 opsPrint('atlas > '+raw,'prompt');atlasArrange(args[2]);return opsPrint(`Applied ${args[2]} layout.`, 'success')}
 return smartPrevExecute(raw)};
opsCompletions.push('graph layout mindmap','graph layout web','graph layout community');
