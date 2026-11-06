"""Browser smoke portability without requiring a running browser in pytest."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser_runtime import chromium_launch_kwargs, screenshot_target


def test_chromium_uses_playwright_managed_binary_when_system_missing(monkeypatch):
    for name in ('ATLAS_TEST_CHROMIUM', 'CHROMIUM_PATH', 'ATLAS_CHROMIUM'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr('browser_runtime.shutil.which', lambda _: None)
    assert chromium_launch_kwargs() == {}


def test_explicit_browser_override_is_validated(tmp_path, monkeypatch):
    path = tmp_path / 'chrome-test'
    path.write_text('mock browser path')
    monkeypatch.setenv('ATLAS_TEST_CHROMIUM', str(path))
    assert chromium_launch_kwargs() == {'executable_path': str(path)}
    path.unlink()
    with pytest.raises(FileNotFoundError, match='ATLAS_TEST_CHROMIUM'):
        chromium_launch_kwargs()


def test_screenshots_default_to_a_writable_os_directory(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_BROWSER_SCREENSHOT_DIR', str(tmp_path / 'screens'))
    target = screenshot_target('atlas-smoke.png')
    assert target == tmp_path / 'screens' / 'atlas-smoke.png'
    assert target.parent.is_dir()
    with pytest.raises(ValueError):
        screenshot_target('../escaped.png')


def test_legacy_smoke_files_have_no_hardcoded_linux_browser_or_mount():
    paths = Path(__file__).resolve().parent.glob('browser_*_smoke.py')
    for path in paths:
        content = path.read_text()
        assert "executable_path='/usr/bin/chromium'" not in content, path.name
        assert '/mnt/data/' not in content, path.name
