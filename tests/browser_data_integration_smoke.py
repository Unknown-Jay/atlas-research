"""Optional headless Chromium test of real v0.18 UI with an authenticated API bridge."""
import asyncio
import os
import tempfile
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright
from browser_runtime import chromium_launch_kwargs, screenshot_target
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base,get_db
from app.main import app
ROOT=Path(__file__).resolve().parents[1]
SCREEN=Path(os.environ.get('ATLAS_V018_SCREENSHOT',str(screenshot_target('atlas_v018_import_preview.png'))))

async def run():
 token='long-test-integration-secret-for-browser'
 before={k:os.environ.get(k) for k in ('ATLAS_API_TOKEN','ATLAS_REQUIRE_TOKEN')}
 os.environ['ATLAS_API_TOKEN']=token;os.environ['ATLAS_REQUIRE_TOKEN']='1'
 try:
  with tempfile.TemporaryDirectory() as folder:
   engine=create_engine(f'sqlite:///{folder}/demo.db',connect_args={'check_same_thread':False});Base.metadata.create_all(engine)
   factory=sessionmaker(bind=engine,expire_on_commit=False)
   def override():
    with factory() as db:yield db
   app.dependency_overrides[get_db]=override
   try:
    with TestClient(app) as client:
     headers={'Authorization':'Bearer '+token}
     pid=client.post('/api/projects',headers=headers,json={'title':'Import research test'}).json()['id']
     async with async_playwright() as p:
      browser=await p.chromium.launch(**chromium_launch_kwargs(),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
      page=await browser.new_page(viewport={'width':1600,'height':990})
      errors=[];page.on('pageerror',lambda x:errors.append(str(x)))
      async def bridge(path,opts):
       def call():
        res=client.request(opts.get('method','GET'),path,headers=opts.get('headers',{}),content=opts.get('body'))
        try:data=res.json()
        except:data={}
        return {'status':res.status_code,'payload':data}
       return await asyncio.to_thread(call)
      await page.expose_function('bridgeFetch',bridge)
      bridge_script="""<script>window.fetch=async(path,opts={})=>{const response=await window.bridgeFetch(path,opts);return {status:response.status,ok:response.status<400,json:async()=>response.payload};};</script>"""
      html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge_script,1)
      page.on('dialog',lambda d:asyncio.create_task(d.accept()))
      await page.set_content(html,wait_until='load')
      await page.locator('#atlasTokenField').fill(token)
      await page.locator('#atlasConnect').click()
      await page.wait_for_function("document.querySelector('#syncState')?.textContent.includes('Saved to database')",timeout=9000)
      print('BRAND:',repr(await page.locator('.brandsub').inner_text())); assert ('V'+app.version) in (await page.locator('.brandsub').inner_text()).upper()
      await page.locator('.atlas-menu-button').filter(has_text='Data').click()
      await page.get_by_role('menuitem',name='Import CSV / GraphML…').click()
      files=page.locator('.atlas-integration-file input[type="file"]')
      await files.nth(0).set_input_files({'name':'nodes.csv','mimeType':'text/csv','buffer':b'id,type,label\na1,Organization,Meridian Lab\nb1,Domain,example.org\nc1,Person,Analyst A\n'})
      await files.nth(1).set_input_files({'name':'edges.csv','mimeType':'text/csv','buffer':b'id,source,target,label,confidence,citation\ne1,a1,b1,uses,Documented,Example source\ne2,a1,c1,associated with,Unverified,\n'})
      await page.get_by_role('button',name='Preview import').click()
      await page.get_by_text('Review · 3 new entities · 2 new relationships').wait_for(timeout=9000)
      assert client.get(f'/api/projects/{pid}',headers=headers).json()['nodes']==[]
      await page.screenshot(path=str(SCREEN),full_page=True)
      await page.get_by_role('button',name='Import selected into investigation').click()
      await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='3'",timeout=9000)
      saved=client.get(f'/api/projects/{pid}',headers=headers).json();assert len(saved['nodes'])==3 and len(saved['edges'])==2
      await page.locator('#atlasLayout').select_option('mindmap');await page.wait_for_timeout(650)
      assert client.get(f'/api/projects/{pid}',headers=headers).json()['nodes'][0]['x']!=saved['nodes'][0]['x'] or client.get(f'/api/projects/{pid}',headers=headers).json()['nodes'][0]['y']!=saved['nodes'][0]['y']
      await page.locator('#atlasLayout').select_option('web');await page.wait_for_timeout(750)
      await page.locator('#atlasLayout').select_option('community');await page.wait_for_timeout(700)
      # Stress the renderer with a larger, fictional imported network.
      many_nodes=['id,type,label']
      types=['Person','Organization','Domain','IP Address','Email','Website','Dataset']
      for i in range(76):many_nodes.append(f"p{i},{types[i%len(types)]},Synthetic Node {i:02d}")
      many_edges=['id,source,target,label,confidence']
      for i in range(1,76):many_edges.append(f"link{i},p0,p{i},related to,Unverified")
      for i in range(1,65):many_edges.append(f"cross{i},p{i},p{i+9},references,Unverified")
      data={'format':'csv','nodesCsv':'\n'.join(many_nodes)+'\n','edgesCsv':'\n'.join(many_edges)+'\n'}
      candidate=client.post(f'/api/projects/{pid}/imports/preview',headers=headers,json=data).json()
      update=client.post(f'/api/projects/{pid}/imports/commit',headers=headers,
        json={**data,'projectVersion':candidate['projectVersion'],'fingerprint':candidate['fingerprint'],
              'nodeKeys':[n['sourceKey'] for n in candidate['nodes']], 'edgeKeys':[e['sourceKey'] for e in candidate['edges']]})
      assert update.status_code==200,update.text
      await page.locator('#newBlank').click()
      await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='0'",timeout=9000)
      await page.get_by_role('button', name='Case', exact=True).click()
      await page.get_by_role('menuitem', name='Change case…').click()
      chooser = page.get_by_role('dialog', name='Change case')
      await chooser.get_by_label('Available cases').select_option(pid)
      open_case = chooser.get_by_role('button', name='Open selected case')
      if await open_case.is_enabled():
          await open_case.click()
      else:
          await chooser.get_by_role('button', name='Cancel').click()
      await chooser.wait_for(state='hidden')
      await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='79'",timeout=9000)
      await page.locator('#atlasLayout').select_option('web')
      await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='79'",timeout=10000)
      await page.wait_for_timeout(950)
      await page.screenshot(path=str(screenshot_target('atlas_v018_smart_layout_preview.png')),full_page=True)
      assert await page.locator('#atlasLayout option[value="radial"]').count()==1
      assert await page.locator('#atlasLayout option[value="grid"]').count()==1
      assert not errors,errors
      await browser.close()
      print('PASS: CSV preview → approved import → saved graph → smart layout modes → no JS errors')
      print('Screenshot:',SCREEN)
   finally:app.dependency_overrides.clear();engine.dispose()
 finally:
  for k,v in before.items():
   if v is None:os.environ.pop(k,None)
   else:os.environ[k]=v
if __name__=='__main__':asyncio.run(run())
