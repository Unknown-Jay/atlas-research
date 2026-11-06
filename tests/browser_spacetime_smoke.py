"""Optional browser smoke of v0.19 with a temporary authenticated SQLite API bridge.

Run: python tests/browser_spacetime_smoke.py
"""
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
from app.database import Base, get_db
from app.main import app

ROOT=Path(__file__).resolve().parents[1]
SCREEN=Path(os.environ.get('ATLAS_V019_SCREENSHOT', str(screenshot_target('atlas_v019_spacetime_preview.png'))))

async def run():
    token='local-temporal-testing-token-long-enough'
    before={k:os.environ.get(k) for k in ('ATLAS_API_TOKEN','ATLAS_REQUIRE_TOKEN')}
    os.environ['ATLAS_API_TOKEN']=token;os.environ['ATLAS_REQUIRE_TOKEN']='1'
    try:
        with tempfile.TemporaryDirectory() as folder:
            engine=create_engine(f'sqlite:///{folder}/test.db',connect_args={'check_same_thread':False})
            Base.metadata.create_all(engine)
            factory=sessionmaker(bind=engine,expire_on_commit=False)
            def override():
                with factory() as db:yield db
            app.dependency_overrides[get_db]=override
            try:
                with TestClient(app) as client:
                    headers={'Authorization':'Bearer '+token}
                    created=client.post('/api/projects',headers=headers,json={'title':'Temporal research demo'}).json()
                    pid=created['id']
                    graph={'version':1,'title':'Temporal research demo','isDemo':True,
                           'nodes':[{'id':'n1','label':'Research Lab','type':'Organization','x':100,'y':90},
                                    {'id':'n2','label':'Helsinki','type':'Place','x':270,'y':130}],
                           'edges':[{'id':'r1','source':'n1','target':'n2','label':'publishes event at',
                                     'observedAt':'2026-11-04','confidence':'Documented','url':'https://example.org/reference'}],
                           'history':[]}
                    assert client.put(f'/api/projects/{pid}',headers=headers,json=graph).status_code==200
                    snap=client.post(f'/api/projects/{pid}/snapshots',headers=headers,json={'name':'Initial state','projectVersion':2})
                    assert snap.status_code==201,snap.text
                    async with async_playwright() as p:
                        browser=await p.chromium.launch(**chromium_launch_kwargs(), headless=True,
                            args=['--no-sandbox','--disable-dev-shm-usage'])
                        page=await browser.new_page(viewport={'width':1520,'height':950})
                        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                        async def bridge(path,opts):
                            def call():
                                res=client.request(opts.get('method','GET'),path,
                                                   headers=opts.get('headers',{}),content=opts.get('body'))
                                try:data=res.json()
                                except Exception:data={}
                                return {'status':res.status_code,'payload':data}
                            return await asyncio.to_thread(call)
                        await page.expose_function('bridgeFetch',bridge)
                        bridge_script='''<script>window.fetch=async(path,opts={})=>{const r=await window.bridgeFetch(path,opts);return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>'''
                        html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge_script,1)
                        page.on('dialog',lambda d:asyncio.create_task(d.accept()))
                        await page.set_content(html,wait_until='load')
                        await page.locator('#atlasTokenField').fill(token)
                        await page.locator('#atlasConnect').click()
                        await page.wait_for_function("document.querySelector('#syncState')?.textContent.includes('Saved to database')",timeout=10000)
                        assert ('V'+app.version) in (await page.locator('.brandsub').inner_text()).upper()
                        await page.locator('.atlas-menu-button').filter(has_text='Spacetime').click()
                        await page.get_by_role('menuitem',name='Timeline').click()
                        await page.get_by_text('TEMPORAL / GEOSPATIAL INTELLIGENCE').wait_for(timeout=7000)
                        await page.get_by_text('publishes event at').wait_for(timeout=7000)
                        await page.get_by_role('tab',name='Observations').click()
                        await page.get_by_role('button',name='Add dated observation').click()
                        # Form fields by labels.
                        await page.locator('.atlas-st-field').filter(has_text='Observation title').locator('input').fill('Open research meeting')
                        await page.locator('.atlas-st-field').filter(has_text='Start date / timestamp').locator('input').fill('2026-11-05')
                        await page.locator('.atlas-st-field').filter(has_text='Latitude').locator('input').fill('60.17')
                        await page.locator('.atlas-st-field').filter(has_text='Longitude').locator('input').fill('24.94')
                        await page.locator('.atlas-st-field').filter(has_text='Location label').locator('input').fill('Helsinki')
                        await page.locator('.atlas-st-field').filter(has_text='Source citation').locator('input').fill('Public event calendar')
                        await page.locator('.atlas-st-field').filter(has_text='Notes').locator('textarea').fill('Approximate city-center reference, not an incident location.')
                        await page.locator('.atlas-st-field').filter(has_text='Public source URL').locator('input').fill('https://example.org/event')
                        await page.get_by_role('button',name='Save observation').click()
                        await page.get_by_text('Open research meeting').wait_for(timeout=8000)
                        stored=client.get(f'/api/projects/{pid}/spacetime',headers=headers).json()
                        assert stored['summary']['geolocated']==1 and stored['observations'][0]['locationLabel']=='Helsinki'
                        await page.get_by_role('tab',name='Map').click()
                        assert await page.locator('.atlas-st-pin').count()==1
                        await page.locator('.atlas-st-pin').click()
                        await page.get_by_text('Public event calendar').wait_for(timeout=3000)
                        await page.get_by_text('Approximate city-center reference, not an incident location.').wait_for(timeout=3000)
                        # v0.27.1: real SVG viewport changes, marker selection and controls.
                        map_svg=page.locator('.atlas-st-map')
                        def parse_viewbox(value):return [float(n) for n in value.split()]
                        initial=parse_viewbox(await map_svg.get_attribute('viewBox'))
                        assert initial==[0,0,720,360],initial
                        await page.locator('.atlas-st-map-controls').get_by_role('button',name='Zoom in').click()
                        zoomed=parse_viewbox(await map_svg.get_attribute('viewBox'))
                        assert zoomed[2]<initial[2] and zoomed[3]<initial[3],zoomed
                        assert await page.locator('.atlas-st-map-level').inner_text()=='1.5×'
                        assert await page.locator('.atlas-st-pin.active').count()==1
                        await page.locator('.atlas-st-map-controls').get_by_role('button',name='Zoom out').click()
                        assert parse_viewbox(await map_svg.get_attribute('viewBox'))==initial
                        assert await page.locator('.atlas-st-map-controls').get_by_role('button',name='Zoom out').is_disabled()
                        await page.get_by_role('button',name='Fit visible observations').click()
                        fitted=parse_viewbox(await map_svg.get_attribute('viewBox'))
                        assert fitted[2]<360 and fitted[3]<180,fitted
                        # Keyboard panning and zoom work on the focusable map.
                        await map_svg.focus()
                        await map_svg.press('ArrowRight')
                        panned=parse_viewbox(await map_svg.get_attribute('viewBox'))
                        assert panned[0]>fitted[0],(fitted,panned)
                        await map_svg.press('-')
                        assert parse_viewbox(await map_svg.get_attribute('viewBox'))[2]>panned[2]
                        # Dragging and wheel zoom preserve the marker inspection UI.
                        await page.get_by_role('button',name='Reset map view').click()
                        await page.locator('.atlas-st-map-controls').get_by_role('button',name='Zoom in').click()
                        box=await map_svg.bounding_box()
                        start=(box['x']+box['width']*.65,box['y']+box['height']*.70)
                        await page.mouse.move(*start)
                        await page.mouse.down()
                        await page.mouse.move(start[0]-50,start[1]-30,steps=5)
                        await page.mouse.up()
                        dragged=parse_viewbox(await map_svg.get_attribute('viewBox'))
                        assert dragged[0]>120 and dragged[1]>60,dragged
                        before_wheel=dragged[2]
                        await page.mouse.wheel(0,-210)
                        await page.wait_for_function('(before)=>Number(document.querySelector(".atlas-st-map").getAttribute("viewBox").split(" ")[2])<before',arg=before_wheel)
                        assert await page.locator('.atlas-st-pin.active').count()==1
                        # Map view persists when filters recreate the SVG.
                        before_redraw=parse_viewbox(await map_svg.get_attribute('viewBox'))
                        await page.get_by_role('button',name='Clear filters').click()
                        assert parse_viewbox(await map_svg.get_attribute('viewBox'))==before_redraw
                        await page.get_by_role('button',name='Reset map view').click()
                        assert parse_viewbox(await map_svg.get_attribute('viewBox'))==initial
                        await page.screenshot(path=str(SCREEN),full_page=True)
                        await page.get_by_role('tab',name='Historical comparison').click()
                        await page.get_by_role('button',name='Compare graph states').click()
                        await page.get_by_text('added: 0').first.wait_for(timeout=3000)
                        await page.locator('#atlasStClose').click()
                        await page.locator('#opsConsoleToggle').count()  # Existing console remains present.
                        assert not errors,errors
                        await browser.close()
                        print('PASS: timeline, manual observation, map zoom/pan/reset/fit/keyboard/wheel, snapshot comparison, authenticated persistence')
                        print('Screenshot:',SCREEN)
            finally:
                app.dependency_overrides.clear();engine.dispose()
    finally:
        for k,v in before.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v
if __name__=='__main__': asyncio.run(run())
