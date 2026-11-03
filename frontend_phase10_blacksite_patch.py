"""Visual-only Blacksite UI finishing layer for Atlas v0.12.

Runs last in make_frontend.py.  No API, data model, or command behavior changes.
"""
from pathlib import Path

root = Path(__file__).resolve().parent
page = root / "app" / "static" / "index.html"
html = page.read_text()
assert html.count("</style>") == 1
assert "ATLAS // COMMAND CENTER" in html
assert "OSINT / INVESTIGATION / ANALYSIS · v0.11" in html
css = (root / "ui" / "blacksite.css").read_text()
assert "ATLAS / BLACKSITE" in css
html = html.replace("</style>", "\n" + css + "\n</style>", 1)
html = html.replace(
    "OSINT / INVESTIGATION / ANALYSIS · v0.11",
    "OSINT / INVESTIGATION / ANALYSIS · v0.12",
    1,
)
html = html.replace(
    "OSINT investigation workbench · v0.11 · operations edition",
    "OSINT investigation workbench · v0.12 · blacksite edition",
    1,
)
# Render the graph like an analytical instrument: luminous focus, restrained
# ambient color on other entities.  All interactions remain unchanged.
replace_once = [
    ("const isUnverified=edge.confidence==='Unverified';const col=edge.confidence==='Documented'?'#2be5ee':edge.confidence==='Probable'?'#cb79ec':'#a7afd6';",
     "const isUnverified=edge.confidence==='Unverified';const col=edge.confidence==='Documented'?'#37bac9':edge.confidence==='Probable'?'#a387cc':'#758494';"),
    ("ctx.lineWidth=chosen?2.7:1.55;ctx.strokeStyle=chosen?'#f0ffff':col;ctx.shadowBlur=chosen?19:11;ctx.shadowColor=col;ctx.globalAlpha=chosen?1:.85;",
     "ctx.lineWidth=chosen?2.2:1.15;ctx.strokeStyle=chosen?'#c4f8ff':col;ctx.shadowBlur=chosen?10:2;ctx.shadowColor=col;ctx.globalAlpha=chosen?1:.78;"),
    ("ctx.shadowColor=chosen?col:'#020812';ctx.shadowBlur=chosen?11:5;roundRect(mx-tw/2,my-12,tw,24,6);ctx.fillStyle=chosen?'#163e51eb':'#07192bea';",
     "ctx.shadowColor=chosen?col:'#020507';ctx.shadowBlur=chosen?6:1;roundRect(mx-tw/2,my-12,tw,24,3);ctx.fillStyle=chosen?'#10232be8':'#0a1217f5';"),
    ("ctx.strokeStyle=chosen?'#92faff':col+'9b';ctx.lineWidth=1;ctx.stroke();ctx.fillStyle=chosen?'#f6ffff':'#d5e6f5';",
     "ctx.strokeStyle=chosen?'#80dce7':col+'8c';ctx.lineWidth=.8;ctx.stroke();ctx.fillStyle=chosen?'#f5fcff':'#b7c7d0';"),
    ("const color=n.type==='Person'?'#e68aef':TYPES[n.type]||'#31d5eb';const radius=selectedNode?36:28;",
     "const color=selectedNode?'#3ed3e2':n.type==='Organization'?'#9c8bcf':n.type==='Person'?'#89bacb':n.type==='Domain'?'#5baaba':n.type==='Email'?'#5eb7bd':n.type==='IP Address'?'#7c9cae':'#a6b0c3';const radius=selectedNode?34:26;"),
    ("ctx.shadowColor=color;ctx.shadowBlur=selectedNode?47:22;ctx.fillStyle='#081b2ddf';",
     "ctx.shadowColor=color;ctx.shadowBlur=selectedNode?23:5;ctx.fillStyle='#091219ee';"),
    ("ctx.lineWidth=selectedNode?2.7:1.65;ctx.strokeStyle=selectedNode?'#fcdeff':color;",
     "ctx.lineWidth=selectedNode?2:1.2;ctx.strokeStyle=selectedNode?'#baf3f9':color;"),
    ("ctx.fillStyle=selectedNode?'#521e57b5':'#0c314552';ctx.fill();ctx.globalAlpha=selectedNode?1:.98;ctx.strokeStyle=selectedNode?'#ffd0f9':color;",
     "ctx.fillStyle=selectedNode?'#12343d99':'#0e1e2488';ctx.fill();ctx.globalAlpha=selectedNode?1:.9;ctx.strokeStyle=selectedNode?'#91dfeb':color;"),
    ("ctx.font=(selectedNode?'700 ':'600 ')+'14px system-ui';",
     "ctx.font=(selectedNode?'650 ':'550 ')+'13px system-ui';"),
    ("roundRect(n.x-nameWidth/2,n.y+18,nameWidth,29,6);ctx.fillStyle=selectedNode?'#1b1a36f3':'#071c2df0';ctx.shadowColor=selectedNode?color:'#000';ctx.shadowBlur=selectedNode?15:5;",
     "roundRect(n.x-nameWidth/2,n.y+18,nameWidth,27,3);ctx.fillStyle=selectedNode?'#12232af5':'#0b1217f5';ctx.shadowColor=selectedNode?color:'#000';ctx.shadowBlur=selectedNode?8:0;"),
    ("ctx.strokeStyle=selectedNode?color:'#3c6685';ctx.stroke();ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#f0faff';",
     "ctx.strokeStyle=selectedNode?color:'#344954';ctx.stroke();ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#e4edf2';"),
    ("ctx.fillStyle='#061729';ctx.fill();ctx.strokeStyle=selectedNode?color:'#366883';",
     "ctx.fillStyle='#080e13';ctx.fill();ctx.strokeStyle=selectedNode?color:'#304750';"),
    ("ctx.fillStyle=selectedNode?'#d8faff':'#a7c9df';",
     "ctx.fillStyle=selectedNode?'#c5f6fa':'#97abb8';"),
]
for before, after in replace_once:
    count = html.count(before)
    assert count == 1, f"Expected one matching renderer block, got {count}: {before[:75]}"
    html = html.replace(before, after, 1)
page.write_text(html)
print(f"Blacksite v0.12 UI generated: {page.stat().st_size:,} bytes")
