"""v0.27.2 hub/bridge layout: topology-only, repeatable and non-destructive."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_hub_layout_is_exposed_in_all_ui_surfaces():
    maintained = (ROOT / 'frontend/src/atlas.js').read_text()
    compat = (ROOT / 'ui/smart_layout.js').read_text()
    assert 'Hub & bridge network' in maintained
    assert 'Hub & bridge (selected anchor)' in maintained
    assert "'graph layout hubs focus'" in maintained
    for marker in ('function atlasHubBridgePlan(', 'function atlasSmartFinalizePositions('):
        assert marker in maintained and marker in compat
    assert 'atlasSmartPlan(project.nodes,project.edges,mode===' in maintained
    assert (ROOT / 'app/static/index.html').read_text() == __import__('make_frontend').render()


@pytest.mark.skipif(not shutil.which('node'), reason='Node.js is required to test the JavaScript planner')
def test_hub_layout_centers_independent_neighborhoods_and_preserves_bridges():
    source = (ROOT / 'frontend/src/atlas.js').read_text()
    pure = source[source.index('function atlasSmartComponents'):source.index('const atlasPreviousArrange')]
    script = pure + r'''
 const nodes=[{id:'A',type:'Person',x:1,y:2},{id:'B',type:'Event',x:3,y:4},
              {id:'bridge1',type:'Domain'},{id:'bridge2',type:'Document'}];
 const edges=[{source:'A',target:'bridge1'},{source:'bridge1',target:'bridge2'},
              {source:'bridge2',target:'B'}];
 for(let i=0;i<9;i++){
  nodes.push({id:'a'+i,type:i%2?'Event':'Person'},{id:'b'+i,type:i%2?'Organization':'Domain'});
  edges.push({source:'A',target:'a'+i},{source:'B',target:'b'+i});
 }
 // Duplicate relationships and bogus endpoints must not change structural grouping.
 const base=JSON.stringify({nodes,edges});
 const original=atlasSmartPlan(nodes,edges,'hubs');
 const again=atlasSmartPlan([...nodes].reverse(),[...edges].reverse(),'hubs');
 const focus=atlasSmartPlan(nodes,edges,'hubs','a0');
 const duplicate=atlasSmartPlan(nodes,[...edges,edges[0],{source:'invalid',target:'A'}],'hubs');
 const coordinates=Object.fromEntries([...original].sort(([a],[b])=>a.localeCompare(b)));
 const equal=(a,b)=>[...a].every(([id,pt])=>Math.abs(pt.x-b.get(id).x)<1e-8&&Math.abs(pt.y-b.get(id).y)<1e-8);
 function along(id){const a=original.get('A'),b=original.get('B'),p=original.get(id);
  const dx=b.x-a.x,dy=b.y-a.y;return ((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy)}
 const a=original.get('A'),b=original.get('B');
 const big=Array.from({length:1500},(_,i)=>({id:'large'+i}));
 const star=big.slice(1).map(n=>({source:'large0',target:n.id}));
 const pLarge=atlasSmartPlan(big,star,'hubs');
 const manyIsolated=atlasSmartPlan(big,[],'hubs');
 const valid=m=>[...m.values()].every(pt=>Number.isFinite(pt.x)&&Number.isFinite(pt.y)&&Math.abs(pt.x)<=45000&&Math.abs(pt.y)<=45000);
 process.stdout.write(JSON.stringify({
  sameInput:base===JSON.stringify({nodes,edges}), count:original.size,
  bounded:valid(original)&&valid(focus)&&valid(pLarge)&&valid(manyIsolated),
  hubsSeparated:Math.hypot(a.x-b.x,a.y-b.y)>1100,
  bridgeBetween:along('bridge1')>.1&&along('bridge1')<.9&&along('bridge2')>.1&&along('bridge2')<.9,
  bridgeOrder:along('bridge1')<along('bridge2'),
  deterministic:equal(original,again)&&equal(original,atlasSmartPlan(nodes,edges,'hubs')),
  duplicatesIgnored:equal(original,duplicate),
  focusDistinct:Math.hypot(focus.get('a0').x-focus.get('A').x,focus.get('a0').y-focus.get('A').y)>400,
  largeCount:pLarge.size,isolatedCount:manyIsolated.size,
  isolatedUnique:new Set([...manyIsolated.values()].map(p=>p.x.toFixed(3)+','+p.y.toFixed(3))).size,
  starUnique:new Set([...pLarge.values()].map(p=>p.x.toFixed(3)+','+p.y.toFixed(3))).size,
  unchangedEdges:edges.length===21,coordCount:Object.keys(coordinates).length
 }));
'''
    result = subprocess.run(['node', '-e', script], capture_output=True, text=True,
                            timeout=45, check=True)
    details = json.loads(result.stdout)
    for key in ('sameInput', 'bounded', 'hubsSeparated', 'bridgeBetween',
                'bridgeOrder', 'deterministic', 'duplicatesIgnored', 'focusDistinct', 'unchangedEdges'):
        assert details[key], (key, details)
    assert details['count'] == details['coordCount'] == 22
    assert details['largeCount'] == details['isolatedCount'] == 1500
    assert details['isolatedUnique'] == details['starUnique'] == 1500
