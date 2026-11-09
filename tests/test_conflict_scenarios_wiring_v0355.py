"""Wiring contract for v0.35.5's guarded API/access/UI integration."""
from pathlib import Path
import ast
from app.version import VERSION

ROOT=Path(__file__).resolve().parents[1]


def test_release_version_is_not_pinned_to_older_release():
    assert tuple(map(int,VERSION.split('.'))) >= (0,35,5)


def test_scenario_router_registered_once():
    source=(ROOT/'app/main.py').read_text()
    ast.parse(source)
    assert source.count('app.include_router(conflict_scenarios.router)') == 1
    assert source.count('from . import conflict_scenarios') == 1


def test_read_only_preview_requires_csrf_but_accepts_viewer_grants():
    source=(ROOT/'app/access_control.py').read_text()
    tree=ast.parse(source)
    assert "'/scenarios/preview'" in source
    assert 'require_access_csrf(request, row, csrf)' in source
    assert any(isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='READ_ONLY_PROJECT_POST_SUFFIXES' for t in n.targets)
               for n in tree.body)


def test_scenario_menu_in_generated_source():
    source=(ROOT/'frontend/src/atlas.js').read_text()
    html=(ROOT/'app/static/index.html').read_text()
    assert source.count('async function atlasScenarioOpen()') == 1
    assert "opsMenu('Scenarios'" in source
    assert 'atlasScenarioOpen' in html
    assert 'scenarios/preview' in html


def test_preview_routes_do_not_modify_graph():
    source=(ROOT/'app/conflict_scenarios.py').read_text()
    assert 'db.commit(' not in source
    assert 'httpx' not in source
    assert 'requests.' not in source
