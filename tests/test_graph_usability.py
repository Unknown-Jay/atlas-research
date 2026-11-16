"""v0.23.2 frontend-only usability contract; browser behavior is covered by browser_graph_usability_smoke.py."""
from pathlib import Path

from app.version import VERSION
from make_frontend import render

ROOT=Path(__file__).resolve().parents[1]


def test_23_2_frontend_is_reproducible():
    assert tuple(map(int, VERSION.split('.'))) >= (0, 23, 2)
    assert render() == (ROOT/'app/static/index.html').read_text()


def test_analysis_launcher_and_render_toolbar_have_distinct_styles():
    css=(ROOT/'frontend/src/atlas.css').read_text()
    assert '.atlas-intel-trigger{top:57px;' in css
    assert '.atlas-perf-toolbar{position:absolute;' in css
    assert '#atlasEntityTypesHeading' in css
    assert '#syncState' in css


def test_zoom_floor_and_persistent_focus_are_present_in_maintained_sources():
    js=(ROOT/'frontend/src/atlas.js').read_text()
    perf=(ROOT/'frontend/src/graph_performance.js').read_text()
    assert 'ATLAS_MIN_ZOOM=0.003' in js
    assert 'Math.max(ATLAS_MIN_ZOOM,Math.min(3' in js
    assert "else if(!atlasPerfSettings.focus)select(null,null)" in js
    assert "!g.additive&&selected&&!atlasPerfSettings.focus" in js
    assert 'atlasPerfPinnedFocus=null;' in js
    assert 'atlasPerfPinnedFocus' in perf
    assert 'function atlasToggleFocusSelection()' in perf
    assert 'atlasPerfSettings.focus=!atlasPerfSettings.focus' in perf
    assert "['Focus selection',()=>{toast(atlasToggleFocusSelection()" in js
    assert 'projectPicker.hidden=true' in js
    assert 'labelHit' in perf and 'circleHit' in perf


def test_sidebar_stays_horizontally_contained():
    css=(ROOT/'frontend/src/atlas.css').read_text()
    assert 'overflow-x:hidden;overflow-y:auto' in css
    assert 'overflow-wrap:anywhere' in css
