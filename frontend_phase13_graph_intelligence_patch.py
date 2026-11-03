"""Reproducible Atlas v0.15 UI extension; must run after Social Intelligence."""
from pathlib import Path
root=Path(__file__).resolve().parent
page=root/'app/static/index.html'
html=page.read_text()
assert html.count('void initializeBackend();')==1
assert 'Social Intelligence' in html
assert 'const opsCompletions=' in html
assert 'atlas-intel-backdrop' not in html
html=html.replace('</style>','\n'+(root/'ui/graph_intelligence.css').read_text()+'\n</style>',1)
html=html.replace('void initializeBackend();',(root/'ui/graph_intelligence.js').read_text()+'\nvoid initializeBackend();',1)
html=html.replace('OSINT / INVESTIGATION / ANALYSIS · v0.14','OSINT / INVESTIGATION / ANALYSIS · v0.15',1)
html=html.replace('OSINT investigation workbench · v0.14 · social intelligence',
                  'OSINT investigation workbench · v0.15 · graph intelligence',1)
page.write_text(html)
print('Graph Intelligence frontend generated:',page.stat().st_size,'bytes')
