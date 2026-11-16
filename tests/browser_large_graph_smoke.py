"""Optional Chromium regression and synthetic large-graph renderer benchmark.

Run directly: python tests/browser_large_graph_smoke.py
Does not contact external providers or mutate a user's database.
"""
import asyncio
import math
import os
import random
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
SCREEN=Path(os.environ.get('ATLAS_V023_SCREENSHOT',str(screenshot_target('atlas_v023_large_graph_preview.png'))))


def synthetic_graph(n=1000,m=3500):
    rng=random.Random(23)
    types=('Organization','Person','Domain','Website','Event','Place','Document','Dataset')
    nodes=[]
    for i in range(n):
        t=i*2.399963229728653
        r=85*math.sqrt(i)
        nodes.append({'id':f'syn{i}','label':f'Synthetic {types[i%8]} {i}',
                      'type':types[i%8],'x':round(r*math.cos(t),3),'y':round(r*math.sin(t),3),
                      'citation':'Synthetic data — not actual intelligence'})
    edges=[]
    for i in range(m):
        a=rng.randrange(n);b=(a+1+rng.randrange(n-1))%n
        edges.append({'id':f'synedge{i}','source':f'syn{a}','target':f'syn{b}',
                      'label':'synthetic connection', 'confidence':('Documented','Probable','Unverified')[i%3],
                      'citation':'Synthetic data — not actual intelligence'})
    return nodes,edges


async def run():
    token='v023-browser-benchmark-token-not-production'
    previous={k:os.environ.get(k) for k in ('ATLAS_API_TOKEN','ATLAS_REQUIRE_TOKEN')}
    os.environ['ATLAS_API_TOKEN']=token;os.environ['ATLAS_REQUIRE_TOKEN']='1'
    try:
      with tempfile.TemporaryDirectory() as folder:
       engine=create_engine(f'sqlite:///{folder}/demo.db',connect_args={'check_same_thread':False});Base.metadata.create_all(engine)
       factory=sessionmaker(bind=engine,expire_on_commit=False)
       def override():
        with factory() as db: yield db
       app.dependency_overrides[get_db]=override
       try:
        with TestClient(app) as client:
         headers={'Authorization':'Bearer '+token}
         pid=client.post('/api/projects',headers=headers,json={'title':'Synthetic large graph'}).json()['id']
         graph=client.get(f'/api/projects/{pid}',headers=headers).json()
         n=int(os.getenv('ATLAS_V023_NODES','1000'));m=int(os.getenv('ATLAS_V023_EDGES','3500'))
         nodes,edges=synthetic_graph(n,m)
         graph.update({'nodes':nodes,'edges':edges})
         answer=client.put(f'/api/projects/{pid}',headers=headers,json=graph)
         assert answer.status_code==200,answer.text
         async with async_playwright() as p:
          browser=await p.chromium.launch(**chromium_launch_kwargs(),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
          page=await browser.new_page(viewport={'width':1650,'height':1000},device_scale_factor=1)
          errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
          async def bridge(path,opts):
           def call():
            res=client.request(opts.get('method','GET'),path,headers=opts.get('headers',{}),content=opts.get('body'))
            try: data=res.json()
            except: data={}
            return {'status':res.status_code,'payload':data}
           return await asyncio.to_thread(call)
          await page.expose_function('bridgeFetch',bridge)
          shim="<script>window.fetch=async(path,opts={})=>{const r=await window.bridgeFetch(path,opts);return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>"
          html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+shim,1)
          page.on('dialog',lambda d:asyncio.create_task(d.accept()))
          await page.set_content(html,wait_until='load')
          await page.locator('#atlasTokenField').fill(token)
          await page.locator('#atlasConnect').click()
          await page.wait_for_function("n=>document.querySelector('#nodeCount')?.textContent===String(n)",arg=n,timeout=20000)
          await page.wait_for_function("window.atlasGraphPerformance?.stats().frames>1",timeout=10000)
          initial=await page.evaluate('window.atlasGraphPerformance.stats()')
          assert initial['totalNodes']==n and initial['totalEdges']==m,initial
          assert initial['renderedNodes']<=n and initial['renderedEdges']<=m,initial
          if os.getenv('ATLAS_GRAPH_CAPTURE_FIT') == '1':
           fit_path = SCREEN.with_name(SCREEN.stem + '_fit' + SCREEN.suffix)
           fit_path.parent.mkdir(parents=True, exist_ok=True)
           await page.screenshot(path=str(fit_path), full_page=True)
          display = page.get_by_role('button', name='Display', exact=True)
          await display.click()
          await page.get_by_role('menuitem', name='Overview rendering').click()
          await page.wait_for_function("window.atlasGraphPerformance.stats().detail==='dots'",timeout=8000)
          assert await page.locator('#atlasPerfFocus').count()==1
          await display.click()
          await page.get_by_role('menuitem', name='Adaptive detail', exact=True).click()
          await page.locator('#search').fill('Synthetic Organization 0')
          await page.locator('.entitybutton').filter(has_text='Synthetic Organization 0').click()
          await display.click()
          await page.get_by_role('menuitem', name='Focus selection').click()
          await page.wait_for_timeout(350)
          # Zoom into a portion of the network; culling now restricts visible elements.
          cv=page.locator('#graph');rect=await cv.bounding_box()
          await page.mouse.move(rect['x']+rect['width']/2,rect['y']+rect['height']/2)
          for i in range(9): await page.mouse.wheel(0,-350)
          await page.wait_for_timeout(500)
          focused=await page.evaluate('window.atlasGraphPerformance.stats()')
          assert focused['renderedNodes']<n,focused
          assert focused['renderedEdges']<m,focused
          assert focused['renderedEdges'] <= focused['eligibleEdges'],focused
          assert await page.locator('.atlas-hud').count()==1
          assert not errors,errors
          SCREEN.parent.mkdir(parents=True,exist_ok=True)
          await page.screenshot(path=str(SCREEN),full_page=True)
          # Renderer settings and camera motion should not edit the stored investigation.
          saved=client.get(f'/api/projects/{pid}',headers=headers).json()
          assert len(saved['nodes'])==n and len(saved['edges'])==m
          print(f'PASS: {n:,} nodes / {m:,} edges · viewport culling · detail LOD · focus controls · no JS errors')
          print('Initial:',initial,'Focused viewport:',focused)
          print('Screenshot:',SCREEN)
          await browser.close()
       finally:app.dependency_overrides.clear();engine.dispose()
    finally:
      for key,value in previous.items():
       if value is None:os.environ.pop(key,None)
       else:os.environ[key]=value

if __name__=='__main__':asyncio.run(run())
