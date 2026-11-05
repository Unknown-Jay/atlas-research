"""Keep v0.28.3 frontend source/release wiring reproducible in CI."""
from pathlib import Path
from make_frontend import render

ROOT = Path(__file__).resolve().parents[1]


def test_contextual_source_is_integrated_and_versioned():
    src = (ROOT / 'frontend/src/contextual_transforms.js').read_text()
    html = render()
    assert '0.28.3' in html
    assert 'id=\'atlasContextTransforms\'' in src
    assert 'atlasContextMenu' in html
    assert 'atlasContextCandidates' in html
    assert 'atlasContextMenu' in html
    assert 'atlas-context-transforms' in html
    assert 'transform selected' in html


def test_no_new_credentials_or_unchecked_provider_import_code():
    js = (ROOT / 'frontend/src/contextual_transforms.js').read_text()
    assert 'api(' not in js  # use existing provider adapters; no bespoke fetches
    assert 'importReviewed(' not in js
    assert 'project.edges.push' not in js
    assert 'project.nodes.push' not in js
    assert 'srcOpen(action.id,node.label)' in js
