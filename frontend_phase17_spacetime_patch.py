"""Atlas v0.19 reproducible UI build: source data timeline and local world map."""
from pathlib import Path
root=Path(__file__).resolve().parent
out=root/'app/static/index.html'
html=out.read_text()
assert 'atlas-integration-overlay' in html
assert 'atlas-st-overlay' not in html
assert 'void initializeBackend();' in html
html=html.replace('</style>', '\n'+(root/'ui/spacetime.css').read_text()+'\n</style>',1)
html=html.replace('void initializeBackend();', (root/'ui/atlas_world_paths.js').read_text()+'\n'+(root/'ui/spacetime.js').read_text()+'\nvoid initializeBackend();',1)
html=html.replace('OSINT investigation workbench · v0.18 · data integration',
                  'OSINT investigation workbench · v0.19 · temporal and geospatial intelligence')
html=html.replace('OSINT / INVESTIGATION / ANALYSIS · v0.18', 'OSINT / INVESTIGATION / ANALYSIS · v0.19')
out.write_text(html)
print('Spacetime Intelligence frontend generated:',out.stat().st_size,'bytes')
