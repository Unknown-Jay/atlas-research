"""v0.23 deterministic renderer geometry, syntax, version and build integrity."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.version import VERSION
from make_frontend import render

ROOT = Path(__file__).resolve().parents[1]


def test_performance_renderer_is_in_compiled_frontend():
    source = (ROOT / 'frontend/src/graph_performance.js').read_text()
    assert 'atlasPerfSegmentVisible' in source
    assert 'atlasPerfDrawFrame' in source
    assert 'requestAnimationFrame(atlasPerfDrawFrame)' in source
    html = render()
    assert html == (ROOT / 'app/static/index.html').read_text()
    assert 'id=\'atlasPerfMode\'' in html or "id='atlasPerfMode'" in html or "atlasPerfMode.id='atlasPerfMode'" in html
    assert 'v' + VERSION in html
    assert tuple(map(int, VERSION.split('.'))) >= (0, 23, 2)


@pytest.mark.skipif(not shutil.which('node'), reason='Node.js needed for browser geometry checks')
def test_spatial_culling_hit_index_and_curved_edges():
    js = (ROOT / 'frontend/src/graph_performance.js').read_text().split('// --- Browser integration:')[0]
    code = js + r'''
    const nodes=[{id:'a',x:-200,y:-100},{id:'b',x:80,y:40},{id:'c',x:400,y:400}, {id:'d',x:800,y:800}];
    const box=atlasPerfBounds({x:0,y:0,scale:1},{w:300,h:200},0);
    const grid=atlasPerfGrid(nodes);
    const out={
      visible:nodes.filter(n=>atlasPerfInBounds(n,box)).map(n=>n.id),
      nearby:atlasPerfNearby(grid,90,50).map(n=>n.id),
      crossing:atlasPerfSegmentVisible({x:-200,y:100},{x:400,y:100},box),
      outside:atlasPerfSegmentVisible({x:-200,y:-100},{x:400,y:-100},box),
      missedDiagonal:atlasPerfSegmentVisible({x:-100,y:350},{x:350,y:-100},box),
      coarse:atlasPerfLod(.3,'auto',1200),
      compact:atlasPerfLod(.66,'auto',200),
      full:atlasPerfLod(1.3,'auto',30),
      override:atlasPerfLod(1.3,'performance',30),
      curve:atlasPerfEdgeGeometry(nodes[0],nodes[1],35),
      sample:atlasPerfSampleEdges(Array.from({length:50},(_,i)=>({edge:{id:'e'+i}})),10,'e49').map(v=>v.edge.id),
    };
    const occupied=new Map();out.first=atlasPerfClaimRect({x:0,y:0,w:60,h:20},occupied);
    out.collides=atlasPerfClaimRect({x:40,y:5,w:60,h:20},occupied);
    out.disjoint=atlasPerfClaimRect({x:110,y:5,w:60,h:20},occupied);
    console.log(JSON.stringify(out));
    '''
    result = subprocess.run(['node', '-e', code], capture_output=True, text=True, check=True, timeout=15)
    payload = json.loads(result.stdout)
    assert payload['visible'] == ['b']
    assert 'b' in payload['nearby'] and 'd' not in payload['nearby']
    assert payload['crossing'] is True and payload['outside'] is False
    assert payload['missedDiagonal'] is True
    assert (payload['coarse'], payload['compact'], payload['full'], payload['override']) == ('dots','compact','full','dots')
    assert len(payload['sample']) == 10 and 'e49' in payload['sample']
    assert payload['first'] is True and payload['collides'] is False and payload['disjoint'] is True
    g=payload['curve']
    assert g['from'] != g['to']
    assert g['control']['x'] != (g['from']['x'] + g['to']['x'])/2


@pytest.mark.skipif(not shutil.which('node'), reason='Node.js needed for syntax check')
def test_assembled_javascript_is_parseable(tmp_path):
    html = render()
    script = html.split('<script>', 1)[1].split('</script>', 1)[0]
    path = tmp_path / 'atlas-assembled.js'
    path.write_text(script)
    subprocess.run(['node', '--check', str(path)], check=True, timeout=10)
