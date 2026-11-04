"""Reproducible Atlas v0.18 Data Integration + Smart Layout build layer."""
from pathlib import Path
root=Path(__file__).resolve().parent
file=root/'app/static/index.html'
html=file.read_text()
assert 'atlas-case-overlay' in html
assert 'atlas-integration-overlay' not in html
assert 'void initializeBackend();' in html
html=html.replace('</style>', '\n'+(root/'ui/data_integration.css').read_text()+'\n'+(root/'ui/smart_layout.css').read_text()+'\n</style>',1)
html=html.replace('void initializeBackend();', (root/'ui/smart_layout.js').read_text()+'\n'+(root/'ui/data_integration.js').read_text()+'\nvoid initializeBackend();',1)
# Version label is regenerated through the pipeline; do not manually patch deployed HTML.
html=html.replace('OSINT / INVESTIGATION / ANALYSIS · v0.17', 'OSINT / INVESTIGATION / ANALYSIS · v0.18')
html=html.replace('OSINT investigation workbench · v0.17 · evidence and case management',
                  'OSINT investigation workbench · v0.18 · data integration')
# The canvas uses node degrees for icon size and a stable, category-based palette.
old="const color=selectedNode?'#3ed3e2':n.type==='Organization'?'#9c8bcf':n.type==='Person'?'#89bacb':n.type==='Domain'?'#5baaba':n.type==='Email'?'#5eb7bd':n.type==='IP Address'?'#7c9cae':'#a6b0c3';const radius=selectedNode?34:26;"
new="const color=atlasSmartColors[n.type]||'#a6b0c3';const degree=atlasNodeDegree.get(n.id)||0;const radius=26+Math.min(16,Math.log2(1+degree)*4)+(selectedNode?6:0);"
assert old in html
html=html.replace(' for(const n of project.nodes){const selectedNode=', ' const atlasNodeDegree=new Map(project.nodes.map(n=>[n.id,0]));for(const e of project.edges){atlasNodeDegree.set(e.source,(atlasNodeDegree.get(e.source)||0)+1);atlasNodeDegree.set(e.target,(atlasNodeDegree.get(e.target)||0)+1)}\n for(const n of project.nodes){const selectedNode=',1)
html=html.replace(old,new,1)
# Shift labels down for important/high-degree hubs so symbols do not overlap the name plate.
html=html.replace("roundRect(n.x-nameWidth/2,n.y+18,nameWidth,27,3);", "roundRect(n.x-nameWidth/2,n.y+18+(radius-26),nameWidth,27,3);",1)
html=html.replace("ctx.fillText(label,n.x,n.y+33);", "ctx.fillText(label,n.x,n.y+33+(radius-26));",1)
html=html.replace("roundRect(n.x-bw/2,n.y+50,bw,16,3);", "roundRect(n.x-bw/2,n.y+50+(radius-26),bw,16,3);",1)
html=html.replace("ctx.fillText(badge,n.x,n.y+58);", "ctx.fillText(badge,n.x,n.y+58+(radius-26));",1)
# Dense graphs: hide most edge labels until zoomed in / selected, reducing visual clutter.
needle="const mx=(a.x+b.x)/2,my=(a.y+b.y)/2-10;ctx.font='500 10px system-ui';"
assert needle in html
html=html.replace(needle,"if(chosen||(project.edges.length<90&&view.scale>=.78)){"+needle,1)
html=html.replace("ctx.fillText(name,mx,my);ctx.restore();", "ctx.fillText(name,mx,my);ctx.restore();}",1)
file.write_text(html)
print('Data Integration + Smart Layout frontend generated:',file.stat().st_size,'bytes')
