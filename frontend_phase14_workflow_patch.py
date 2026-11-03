"""Reproducible Atlas v0.16 Workflow Engine frontend injection."""
from pathlib import Path
root=Path(__file__).resolve().parent
page=root/'app/static/index.html'
html=page.read_text()
assert 'atlas-intel-backdrop' in html
assert 'void initializeBackend();' in html
assert 'atlas-workflow-backdrop' not in html
html=html.replace('</style>', '\n'+(root/'ui/workflow_engine.css').read_text()+'\n</style>',1)
html=html.replace('void initializeBackend();',(root/'ui/workflow_engine.js').read_text()+'\nvoid initializeBackend();',1)
html=html.replace('OSINT / INVESTIGATION / ANALYSIS · v0.15','OSINT / INVESTIGATION / ANALYSIS · v0.16',1)
html=html.replace('OSINT investigation workbench · v0.15 · graph intelligence',
                  'OSINT investigation workbench · v0.16 · workflow automation',1)
page.write_text(html)
print('Workflow Engine frontend generated:',page.stat().st_size,'bytes')
