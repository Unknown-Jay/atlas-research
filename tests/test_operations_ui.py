"""Static integration checks for reproducible command-center frontend assets."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def test_operations_generator_is_in_build_chain():
    script=(ROOT/'make_frontend.py').read_text()
    assert "frontend_phase9_operations_patch.py" in script
    assert "frontend_phase8_luminous_patch.py" in script
    assert script.index('frontend_phase8_luminous_patch.py') < script.index('frontend_phase9_operations_patch.py')

def test_command_center_restricted_and_available():
    js=(ROOT/'ui/operations.js').read_text()
    assert 'atlas-console' in js
    assert 'graph select all' in js
    assert 'opsSaveMove' in js
    assert 'opsMenuInit()' in js
    assert 'eval(' not in js
    assert 'child_process' not in js
    assert 'subprocess' not in js
    assert 'shell: true' not in js

def test_final_html_contains_menus_console_and_graph_tools():
    html=(ROOT/'app/static/index.html').read_text()
    for marker in ['ATLAS // COMMAND CENTER','atlas-menu-bar','atlas-group-controls',
                   'mode-dock','mode-float','mode-max','atlas > ']:
        assert marker in html
