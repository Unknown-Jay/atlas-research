"""Atlas v0.20: append source-maintained monitoring UI after v0.19 generation."""
from pathlib import Path
root=Path(__file__).resolve().parent
out=root/'app/static/index.html'
html=out.read_text()
assert 'atlas-st-overlay' in html
assert 'atlas-mon-overlay' not in html
assert 'void initializeBackend();' in html
html=html.replace('</style>','\n'+(root/'ui/research_monitoring.css').read_text()+'\n</style>',1)
html=html.replace('void initializeBackend();', (root/'ui/research_monitoring.js').read_text()+'\nvoid initializeBackend();',1)
html=html.replace('OSINT / INVESTIGATION / ANALYSIS · v0.19','OSINT / INVESTIGATION / ANALYSIS · v0.20')
html=html.replace('OSINT investigation workbench · v0.19 · temporal and geospatial intelligence',
                  'OSINT investigation workbench · v0.20 · research monitoring')
out.write_text(html)
print('Research Monitoring frontend generated:',out.stat().st_size,'bytes')
