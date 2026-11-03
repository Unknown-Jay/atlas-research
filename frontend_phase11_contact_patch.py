"""Reproducible Atlas v0.13 frontend: Contact Intelligence only."""
from pathlib import Path
root=Path(__file__).resolve().parent
page=root/'app/static/index.html'
html=page.read_text()
assert 'void initializeBackend();' in html
assert 'const TYPES={Domain:' in html
assert 'const SYMBOL={Domain:' in html
assert '<option>Email</option><option>Username</option>' in html
html=html.replace('const TYPES={Domain:',"const TYPES={Phone:'#6ca9b8',Domain:",1)
html=html.replace('const SYMBOL={Domain:',"const SYMBOL={Phone:'☎',Domain:",1)
html=html.replace('<option>Email</option><option>Username</option>',
                  '<option>Email</option><option>Phone</option><option>Username</option>',1)
# Include a real phone handset pictogram in the existing canvas icon renderer.
assert 'const doc=()=>{' in html
html=html.replace('const doc=()=>{',
 '''const phone=()=>{ctx.beginPath();ctx.moveTo(-7,-10);ctx.lineTo(-10,-6);ctx.bezierCurveTo(-7,4,1,11,6,10);ctx.lineTo(10,6);ctx.lineTo(5,2);ctx.lineTo(2,5);ctx.bezierCurveTo(-1,3,-4,0,-5,-3);ctx.lineTo(-2,-6);ctx.closePath();ctx.stroke()};
 const doc=()=>{''',1)
assert "type==='Email'?mail:type==='IP Address'?server:" in html
html=html.replace("type==='Email'?mail:type==='IP Address'?server:",
                  "type==='Email'?mail:type==='Phone'?phone:type==='IP Address'?server:",1)
css=(root/'ui/contact_intelligence.css').read_text()
js=(root/'ui/contact_intelligence.js').read_text()
html=html.replace('</style>','\n'+css+'\n</style>',1)
html=html.replace('void initializeBackend();',js+'\nvoid initializeBackend();',1)
html=html.replace('OSINT / INVESTIGATION / ANALYSIS · v0.12','OSINT / INVESTIGATION / ANALYSIS · v0.13',1)
html=html.replace('OSINT investigation workbench · v0.12 · blacksite edition',
                  'OSINT investigation workbench · v0.13 · contact intelligence',1)
page.write_text(html)
print('Contact Intelligence frontend generated:',page.stat().st_size,'bytes')
