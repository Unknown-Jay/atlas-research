"""Atlas v0.23 usability regression, against an isolated disposable DB.

Run: python tests/browser_graph_usability_smoke.py
Requires Chromium and Playwright. No user data or external providers used.
"""
import asyncio
import os
import tempfile
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from playwright.async_api import async_playwright
from browser_runtime import chromium_launch_kwargs, screenshot_target
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base, get_db
from app.main import app

ROOT=Path(__file__).resolve().parents[1]


def overlaps(a,b):
    return a['x'] < b['x']+b['w'] and a['x']+a['w'] > b['x'] and a['y'] < b['y']+b['h'] and a['y']+a['h'] > b['y']

async def main():
    token='disposable-atlas-usability-test-token'
    previous={key: os.environ.get(key) for key in ('ATLAS_API_TOKEN','ATLAS_REQUIRE_TOKEN')}
    os.environ['ATLAS_API_TOKEN']=token
    os.environ['ATLAS_REQUIRE_TOKEN']='1'
    try:
        with tempfile.TemporaryDirectory() as folder:
            engine=create_engine(f'sqlite:///{folder}/demo.db',connect_args={'check_same_thread':False})
            Base.metadata.create_all(engine)
            session=sessionmaker(bind=engine,expire_on_commit=False)
            def get_test_db():
                with session() as db:
                    yield db
            app.dependency_overrides[get_db]=get_test_db
            try:
                with TestClient(app) as client:
                    headers={'Authorization':'Bearer '+token}
                    pid=client.post('/api/projects',headers=headers,json={'title':'Iran–Israel–US Cyber Conflict'}).json()['id']
                    existing=client.get(f'/api/projects/{pid}',headers=headers).json()
                    existing['nodes']=[
                       {'id':'a','label':'Northwind Test','type':'Organization','x':-170,'y':0},
                       {'id':'b','label':'Archive Example','type':'Domain','x':140,'y':-45},
                       {'id':'c','label':'Research Note','type':'Document','x':90,'y':160},
                    ]
                    existing['edges']=[{'id':'ab','source':'a','target':'b','label':'fictional relationship',
                         'confidence':'Unverified','citation':'Synthetic test only'}]
                    saved=client.put(f'/api/projects/{pid}',headers=headers,json=existing)
                    assert saved.status_code==200,saved.text
                    async with async_playwright() as playwright:
                        browser=await playwright.chromium.launch(**chromium_launch_kwargs(),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                        for width,height in [(1440,900),(800,800),(550,850)]:
                            print('VIEWPORT',width, flush=True)
                            page=await browser.new_page(viewport={'width':width,'height':height})
                            errors=[]
                            page.on('pageerror',lambda e:errors.append(str(e)))
                            async def bridge(path, opts):
                                def request():
                                    result=client.request(opts.get('method','GET'),path,headers=opts.get('headers',{}),content=opts.get('body'))
                                    try: data=result.json()
                                    except: data={}
                                    return {'status':result.status_code,'body':data}
                                return await asyncio.to_thread(request)
                            await page.expose_function('atlasBridgeFetch',bridge)
                            shim='<script>window.fetch=async(p,o={})=>{let x=await atlasBridgeFetch(p,o);return {ok:x.status<400,status:x.status,json:async()=>x.body}}</script>'
                            html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+shim,1)
                            await page.set_content(html,wait_until='load')
                            await page.locator('#atlasTokenField').fill(token)
                            await page.locator('#atlasConnect').click()
                            await page.wait_for_function("() => document.querySelector('#syncState')?.textContent.includes('Saved to database') && document.querySelector('#atlasPerfCounts') && document.querySelector('.atlas-project-picker-text')?.textContent===document.querySelector('#serverProjects')?.selectedOptions[0]?.textContent && window.atlasGraphPerformance?.stats().frames>0")
                            print('READY',width, flush=True)
                            # Geometry checks: no collision among graph controls.
                            boxes=await page.evaluate('''() => Object.fromEntries(['.atlas-intel-trigger','.atlas-perf-toolbar','.atlas-group-controls','#serverProjects','#syncState','#atlasTypeFilter','#atlasEntityTypesHeading'].map(s=>{let b=document.querySelector(s).getBoundingClientRect();return [s,{x:b.left,y:b.top,w:b.width,h:b.height}]}))''')
                            assert not overlaps(boxes['.atlas-intel-trigger'], boxes['.atlas-perf-toolbar']),('Analysis/performance overlap',width,boxes)
                            assert not overlaps(boxes['.atlas-intel-trigger'], boxes['.atlas-group-controls']),('Analysis/selection overlap',width,boxes)
                            assert boxes['#serverProjects']['y']+boxes['#serverProjects']['h']+5<=boxes['#syncState']['y'],('Project/status overlap',width,boxes)
                            assert boxes['#atlasTypeFilter']['y']+boxes['#atlasTypeFilter']['h']+8<=boxes['#atlasEntityTypesHeading']['y'],('Entity types overlap',width,boxes)
                            rail=await page.evaluate("""() => {const scroll=document.querySelector('.atlas-sidebar-scroll');const select=document.querySelector('#serverProjects');const status=document.querySelector('#syncState');const note=status.nextElementSibling;const box=e=>{const r=e.getBoundingClientRect();return {left:r.left,right:r.right,width:r.width}};return {scrollWidth:scroll.scrollWidth,clientWidth:scroll.clientWidth,scrollLeft:scroll.scrollLeft,container:box(scroll),select:box(select),status:box(status),note:box(note)}}""")
                            assert rail['scrollWidth']<=rail['clientWidth']+2,('Sidebar horizontal overflow',width,rail)
                            assert rail['select']['left']>=rail['container']['left'] and rail['select']['right']<=rail['container']['right'],('Project selector clipped',width,rail)
                            assert rail['status']['left']>=rail['container']['left'] and rail['note']['left']>=rail['container']['left'],('Project help/status clipped',width,rail)
                            # Native select remains usable but selected title is fully wrapped.
                            title=await page.locator('.atlas-project-picker-text').text_content()
                            assert title==await page.locator('#serverProjects').evaluate('(el)=>el.selectedOptions[0]?.textContent'),('Project title truncated',width,title)
                            if width==1440: assert title=='Iran–Israel–US Cyber Conflict'
                            labelbox=await page.locator('.atlas-project-picker-text').bounding_box()
                            shellbox=await page.locator('.atlas-project-picker-shell').bounding_box()
                            assert labelbox['x']>=shellbox['x'] and labelbox['x']+labelbox['width']<=shellbox['x']+shellbox['width'],('Visible project label escapes selector',width,labelbox,shellbox)
                            # Focus must survive blank clicks and panning, exiting only on explicit controls.
                            if width==1440:
                                await page.wait_for_function("() => document.querySelector('#syncState')?.textContent.includes('Saved to database')")
                                await page.evaluate("() => document.querySelector('.entitybutton')?.click()")
                                await page.locator('#atlasPerfFocus').check()
                                await page.wait_for_function("() => document.querySelector('#atlasPerfCounts')?.textContent.includes('neighbor focus')", timeout=5000)
                                cv=await page.locator('#graph').bounding_box()
                                blank_x=cv['x']+cv['width']-65
                                blank_y=cv['y']+cv['height']-105
                                # Empty click must not end focus.
                                await page.mouse.click(blank_x,blank_y)
                                await page.wait_for_timeout(200)
                                assert 'neighbor focus' in (await page.locator('#atlasPerfCounts').text_content())
                                # A pan gesture must not end focus either.
                                await page.mouse.move(blank_x,blank_y)
                                await page.mouse.down()
                                await page.mouse.move(blank_x-90,blank_y-50,steps=8)
                                await page.mouse.up()
                                await page.wait_for_timeout(200)
                                assert 'neighbor focus' in (await page.locator('#atlasPerfCounts').text_content())
                                # Explicit Clear does end focus and leaves the checkbox armed.
                                await page.locator('.atlas-group-controls').get_by_role('button',name='Clear').click()
                                await page.wait_for_function("() => !document.querySelector('#atlasPerfCounts')?.textContent.includes('neighbor focus')",timeout=5000)
                                assert await page.locator('#atlasPerfFocus').is_checked(), 'Clear should leave focus ready for a new selection'
                                await page.evaluate("() => document.querySelector('.entitybutton')?.click()")
                                await page.wait_for_function("() => document.querySelector('#atlasPerfCounts')?.textContent.includes('neighbor focus')")
                                # Unchecking Focus is the second explicit way to end focus.
                                await page.locator('#atlasPerfFocus').uncheck()
                                await page.wait_for_function("() => !document.querySelector('#atlasPerfCounts')?.textContent.includes('neighbor focus')",timeout=5000)
                                await page.locator('#atlasPerfFocus').check()
                                await page.wait_for_function("() => document.querySelector('#atlasPerfCounts')?.textContent.includes('neighbor focus')",timeout=5000)
                                await page.evaluate("() => {document.querySelector('.atlas-sidebar-scroll').scrollTop=0;document.querySelector('#fit').click()}")
                                await page.wait_for_timeout(250)
                                await page.screenshot(path=str(screenshot_target('Atlas_v0_23_2_usability_preview.png')),full_page=True)
                                # Zoom-out button should go well below the old 25% limit.
                                for _ in range(15):
                                    await page.locator('.atlas-stage-right button[title="Zoom out"]').click()
                                await page.wait_for_timeout(150)
                                hud=await page.locator('#atlasHudStatus').text_content()
                                percentage=int(hud.split('% ZOOM')[0].split('·')[-1].strip())
                                assert percentage<25,hud
                                # Import an extremely wide graph: Fit must show both endpoints.
                                import json
                                wide={'title':'Wide synthetic data','nodes':[{'id':'x','type':'Place','label':'West','x':-45000,'y':-24000},
                                  {'id':'y','type':'Place','label':'East','x':45000,'y':24000}], 'edges':[]}
                                await page.locator('#importFile').set_input_files({'name':'wide.json','mimeType':'application/json','buffer':json.dumps(wide).encode()})
                                await page.wait_for_timeout(400)
                                hud=await page.locator('#atlasHudStatus').text_content()
                                percentage=int(hud.split('% ZOOM')[0].split('·')[-1].strip())
                                assert percentage<5,hud
                            print('CHECKED',width, flush=True)
                            assert not errors,(width,errors)
                            await page.wait_for_timeout(150)
                            await page.close()
                        await browser.close()
                        print('PASS: 3 responsive viewports; sidebar contains project text; focus persists through clicks/panning; explicit Clear/uncheck; deep zoom')
            finally:
                app.dependency_overrides.clear()
                engine.dispose()
    finally:
        for key,value in previous.items():
            if value is None: os.environ.pop(key,None)
            else: os.environ[key]=value

if __name__=='__main__': asyncio.run(main())
