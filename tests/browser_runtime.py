"""Portable runtime settings for directly executable Atlas Playwright smoke scripts.

Prefer a user-chosen Chromium binary, otherwise use a system browser when
present. If neither is available, Playwright uses its installed managed browser.
Screenshots default to the OS temporary directory, never a hardcoded Linux mount.
"""
import os
from pathlib import Path
import shutil
import tempfile


def chromium_launch_kwargs():
    for key in ("ATLAS_TEST_CHROMIUM", "CHROMIUM_PATH", "ATLAS_CHROMIUM"):
        override = os.environ.get(key)
        if override:
            path = Path(override).expanduser()
            if not path.is_file():
                raise FileNotFoundError(f"{key} points to a missing Chromium binary: {path}")
            return {"executable_path": str(path)}
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        path = shutil.which(name)
        if path:
            return {"executable_path": path}
    # Playwright chooses its installed Chromium (works on macOS without /usr/bin).
    return {}


def screenshot_target(filename: str) -> Path:
    if not filename or Path(filename).name != filename:
        raise ValueError("Screenshot filename must not contain directories")
    directory = Path(os.environ.get("ATLAS_BROWSER_SCREENSHOT_DIR", tempfile.gettempdir()))
    directory.mkdir(parents=True, exist_ok=True)
    return directory / filename
