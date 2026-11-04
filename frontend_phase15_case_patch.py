"""Reproducible Atlas v0.17 Case Management frontend injection."""
from pathlib import Path
root=Path(__file__).resolve().parent
page=root/'app/static/index.html'
html=page.read_text()
assert 'atlas-workflow-backdrop' in html
assert 'void initializeBackend();' in html
assert 'atlas-case-overlay' not in html
html=html.replace('</style>','\n'+(root/'ui/case_management.css').read_text()+'\n</style>',1)
html=html.replace('void initializeBackend();',(root/'ui/case_management.js').read_text()+'\nvoid initializeBackend();',1)
html=html.replace('OSINT / INVESTIGATION / ANALYSIS · v0.16','OSINT / INVESTIGATION / ANALYSIS · v0.17',1)
html=html.replace('OSINT investigation workbench · v0.16 · workflow automation',
                  'OSINT investigation workbench · v0.17 · evidence and case management',1)
page.write_text(html)
print('Case Management frontend generated:',page.stat().st_size,'bytes')
