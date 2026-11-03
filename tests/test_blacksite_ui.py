"""UI-only build checks for the Blacksite refinement."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_blacksite_source_is_last_in_frontend_chain():
    source = (ROOT / 'make_frontend.py').read_text()
    assert source.index('frontend_phase9_operations_patch.py') < source.index('frontend_phase10_blacksite_patch.py')
    assert (ROOT / 'ui/blacksite.css').exists()


def test_blacksite_generated_ui_retains_existing_operations_and_form_security():
    html = (ROOT / 'app/static/index.html').read_text()
    assert 'ATLAS / BLACKSITE' in html
    assert ('OSINT / INVESTIGATION / ANALYSIS · v0.12' in html or
            'OSINT / INVESTIGATION / ANALYSIS · v0.13' in html or
            'OSINT / INVESTIGATION / ANALYSIS · v0.14' in html or
            'OSINT / INVESTIGATION / ANALYSIS · v0.15' in html)
    assert 'ATLAS // COMMAND CENTER' in html
    assert 'atlas-group-controls' in html
    assert 'atlas-menu-bar' in html
    assert 'atlas-inspect-tabs' in html
    assert 'Atlas commands only' in html or 'ATLAS COMMANDS ONLY' in html


def test_blacksite_patch_is_visual_only():
    source = (ROOT / 'frontend_phase10_blacksite_patch.py').read_text()
    assert 'html.replace(' in source
    assert 'DATABASE_URL' not in source
    assert 'SQLAlchemy' not in source
    assert 'subprocess' not in source
