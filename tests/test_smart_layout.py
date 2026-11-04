"""Deterministic layout unit checks using the pure JavaScript layout planner."""
import json
import shutil
import subprocess
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.skipif(not shutil.which('node'),reason='Node.js only used for frontend algorithm checks')
def test_smart_layouts_are_bounded_and_separate_hubs():
    source=(ROOT/'ui/smart_layout.js').read_text()
    pure=source[source.index('function atlasSmartComponents'):source.index('const atlasPreviousArrange')]
    script=pure+'''
    const nodes=Array.from({length:320},(_,i)=>({id:'node'+i,label:'Name'+i}));
    const edges=nodes.slice(1).map((n,i)=>({source:'node0',target:n.id}));
    const out={};
    for(const mode of ['web','mindmap','community']){
     const pos=atlasSmartPlan(nodes,edges,mode);const p=[...pos.values()];
     out[mode]={count:p.length,valid:p.every(v=>Number.isFinite(v.x)&&Number.isFinite(v.y)&&Math.abs(v.x)<=45000&&Math.abs(v.y)<=45000),
       unique:new Set(p.map(q=>q.x.toFixed(2)+','+q.y.toFixed(2))).size};
     const again=atlasSmartPlan(nodes,edges,mode);
     out[mode].deterministic=JSON.stringify([...pos])===JSON.stringify([...again]);
    }
    process.stdout.write(JSON.stringify(out));
    '''
    result=subprocess.run(['node','-e',script],capture_output=True,text=True,timeout=35,check=True)
    payload=json.loads(result.stdout)
    for mode in ('web','mindmap','community'):
        assert payload[mode]['count']==320
        assert payload[mode]['valid']
        assert payload[mode]['unique']==320
        assert payload[mode]['deterministic']
