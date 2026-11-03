"""Shared Phase 4 browser auth patch on top of generated Phase 3-compatible UI."""
from pathlib import Path
p=Path(__file__).parent/'app/static/index.html'
html=p.read_text().replace('v0.4','v0.5')
anchor="const projectPicker=$('serverProjects'), syncLabel=$('syncState');"
assert anchor in html
insertion='''
let atlasToken='';
try { atlasToken=sessionStorage.getItem('atlas-api-token')||'' } catch {}
const loginBox=document.createElement('div');loginBox.className='atlas-login';loginBox.hidden=true;
loginBox.innerHTML='<label for="atlasTokenField" class="fineprint">This server requires an API access token</label><input id="atlasTokenField" class="input" type="password" autocomplete="off" placeholder="Paste ATLAS_API_TOKEN" style="margin:8px 0;width:100%"><button class="button" type="button" id="atlasConnect">Connect</button> <button class="button quiet" type="button" id="atlasLogout" aria-label="Clear session token">Clear token</button>';
panel.append(loginBox);
const atlasTokenField=$('atlasTokenField');
function showAtlasLogin(){loginBox.hidden=false;syncStatus('Authentication required — enter your API token','#ffb47a');}
$('atlasConnect').onclick=()=>{atlasToken=atlasTokenField.value.trim();if(!atlasToken){toast('Please enter an API token');return}try{sessionStorage.setItem('atlas-api-token',atlasToken)}catch{};void initializeBackend()};
$('atlasLogout').onclick=()=>{atlasToken='';atlasTokenField.value='';try{sessionStorage.removeItem('atlas-api-token')}catch{};serverReady=false;showAtlasLogin();};
atlasTokenField.addEventListener('keydown',e=>{if(e.key==='Enter')$('atlasConnect').click()});
'''
html=html.replace(anchor,anchor+'\n'+insertion)
old="const response=await fetch(path,{...opts,headers:{Accept:'application/json',...(opts.body?{'Content-Type':'application/json'}:{}),...(opts.headers||{})}});"
new="const response=await fetch(path,{...opts,headers:{Accept:'application/json',...(atlasToken?{Authorization:'Bearer '+atlasToken}:{}),...(opts.body?{'Content-Type':'application/json'}:{}),...(opts.headers||{})}});"
assert old in html
html=html.replace(old,new)
old="await activateServerProject(record.id);\n }catch(err){serverReady=false;syncStatus('Backend unavailable: launch the Python server','#ffb47a');toast('Cannot connect to the local database API')}"
new="await activateServerProject(record.id);loginBox.hidden=true;atlasTokenField.value='';\n }catch(err){serverReady=false;if(err.status===401){showAtlasLogin()}else{syncStatus('Backend unavailable: launch the Python server','#ffb47a');toast('Cannot connect to the local database API')}}"
assert old in html
html=html.replace(old,new)
html=html.replace('</style>', '.atlas-login{margin-top:12px;padding:10px;border:1px solid #8f7744;border-radius:8px}.atlas-login[hidden]{display:none}\n</style>')
p.write_text(html)
print('Phase 4 login panel generated:',p)
