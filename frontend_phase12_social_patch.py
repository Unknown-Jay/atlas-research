"""Reproducible Atlas Social Intelligence frontend layer (v0.14)."""
from pathlib import Path
root=Path(__file__).resolve().parent
page=root/'app/static/index.html'
html=page.read_text()
assert 'void initializeBackend();' in html
assert 'Contact Intelligence' in html
# Source links for non-Wikidata findings are their original profile URLs.
old="url:r.externalId?`https://www.wikidata.org/wiki/${r.externalId}`:''"
assert old in html
html=html.replace(old,"url:r.sourceUrl||''",1)
# A handle is not a Person node: give Username entities a distinct @ symbol.
assert 'const person=()=>{' in html
html=html.replace('const person=()=>{',
 '''const usernameGlyph=()=>{ctx.font='bold 21px ui-monospace,Menlo,monospace';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText('@',0,0)};
 const person=()=>{''',1)
assert "type==='Person'?person" in html
html=html.replace("type==='Person'?person","type==='Username'?usernameGlyph:type==='Person'?person",1)
html=html.replace('</style>','\n'+(root/'ui/social_intelligence.css').read_text()+'\n</style>',1)
html=html.replace('void initializeBackend();',(root/'ui/social_intelligence.js').read_text()+'\nvoid initializeBackend();',1)
html=html.replace('OSINT / INVESTIGATION / ANALYSIS · v0.13','OSINT / INVESTIGATION / ANALYSIS · v0.14',1)
html=html.replace('OSINT investigation workbench · v0.13 · contact intelligence',
                  'OSINT investigation workbench · v0.14 · social intelligence',1)
page.write_text(html)
print('Social Intelligence frontend generated:',page.stat().st_size,'bytes')
