"""Atlas Operations UI: embedded, reproducible CSS + JS for graph and console tools."""
from pathlib import Path
root = Path(__file__).resolve().parent
path = root / 'app' / 'static' / 'index.html'
html = path.read_text()
css = (root / 'ui' / 'operations.css').read_text()
js = (root / 'ui' / 'operations.js').read_text()
assert '</style>' in html
assert html.count('void initializeBackend();') == 1
html = html.replace('</style>', '\n' + css + '\n</style>', 1)
html = html.replace('void initializeBackend();', js + '\nvoid initializeBackend();', 1)
html = html.replace('OSINT investigation workbench · v0.10 · database edition', 'OSINT investigation workbench · v0.11 · operations edition')
path.write_text(html)
print(f'Operations Console generated: {path.stat().st_size:,} bytes')
