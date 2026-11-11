"""Optional interactive Chromium smoke for v0.17 Case Management (mock transport)."""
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
SCREENSHOT=Path(os.environ.get('ATLAS_CASE_SCREENSHOT',str(screenshot_target('atlas_v017_case_preview.png'))))


async def run():
    old={k:os.environ.get(k) for k in ('ATLAS_API_TOKEN','ATLAS_REQUIRE_TOKEN')}
    token='long-test-case-management-secret-for-smoke'
    os.environ['ATLAS_API_TOKEN']=token;os.environ['ATLAS_REQUIRE_TOKEN']='1'
    try:
        with tempfile.TemporaryDirectory() as folder:
            engine=create_engine(f'sqlite:///{folder}/case.db',connect_args={'check_same_thread':False})
            Base.metadata.create_all(engine)
            factory=sessionmaker(bind=engine,expire_on_commit=False)
            def override():
                with factory() as db:yield db
            app.dependency_overrides[get_db]=override
            try:
                with TestClient(app) as client:
                    auth={'Authorization':'Bearer '+token}
                    assert client.get('/api/projects').status_code==401
                    stay=client.post('/api/projects',headers=auth,json={'title':'Other case'}).json()['id']
                    pid=client.post('/api/projects',headers=auth,json={'title':'Case Northstar'}).json()['id']
                    graph={'title':'Case Northstar','version':1,'nodes':[
                        {'id':'n1','label':'Meridian Lab','type':'Organization','x':0,'y':0},
                        {'id':'n2','label':'example.org','type':'Domain','x':140,'y':-55},
                        {'id':'n3','label':'Subject A','type':'Person','x':-140,'y':-55},
                        {'id':'n4','label':'192.0.2.7','type':'IP Address','x':90,'y':120}],
                        'edges':[{'id':'e1','source':'n1','target':'n2','label':'uses domain',
                                  'confidence':'Documented','citation':'Fictional source reference','url':'https://example.org/source'},
                                 {'id':'e2','source':'n1','target':'n3','label':'associated with',
                                  'confidence':'Unverified'}], 'history':[]}
                    assert client.put(f'/api/projects/{pid}',headers=auth,json=graph).status_code==200
                    async with async_playwright() as pw:
                        browser=await pw.chromium.launch(headless=True,**chromium_launch_kwargs(),args=['--no-sandbox','--disable-dev-shm-usage'])
                        page=await browser.new_page(viewport={'width':1600,'height':990},device_scale_factor=1)
                        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                        reject_next_switch = True

                        async def bridged(path,opts):
                            nonlocal reject_next_switch
                            if reject_next_switch and path == '/api/projects/' + stay and opts.get('method', 'GET') == 'GET':
                                reject_next_switch = False
                                return {'status': 403, 'payload': {'detail': 'Case unavailable in this fixture'}}
                            def fetch():
                                resp=client.request(opts.get('method','GET'),path,headers=opts.get('headers',{}),content=opts.get('body'))
                                try:data=resp.json()
                                except:data={}
                                return {'status':resp.status_code,'payload':data}
                            return await asyncio.to_thread(fetch)
                        await page.expose_function('bridgeFetch',bridged)
                        bridge="""<script>window.fetch=async(path,opts={})=>{const response=await window.bridgeFetch(path,opts);return {status:response.status,ok:response.status<400,json:async()=>response.payload};};</script>"""
                        html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge,1)
                        page.on('dialog',lambda d:asyncio.create_task(d.accept()))
                        await page.set_content(html,wait_until='load')
                        await page.locator('#atlasTokenField').fill(token)
                        await page.locator('#atlasConnect').click()
                        await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='4'",timeout=9000)
                        case_menu = page.get_by_role('button', name='Case', exact=True)
                        await case_menu.focus()
                        await page.keyboard.press('Enter')
                        await page.get_by_role('menuitem', name='Change case…').wait_for()
                        await page.keyboard.press('ArrowDown')
                        assert await page.evaluate("document.activeElement.textContent") == 'Browse cases'
                        await page.keyboard.press('Escape')
                        assert await case_menu.evaluate("el => el === document.activeElement")
                        await case_menu.click()
                        await page.get_by_role('menuitem', name='Change case…').click()
                        chooser = page.get_by_role('dialog', name='Change case')
                        await chooser.get_by_label('Available cases').select_option(stay)
                        await chooser.get_by_role('button', name='Open selected case').click()
                        await chooser.get_by_text('Case unavailable in this fixture', exact=True).wait_for()
                        assert await page.locator('#serverProjects').input_value() == pid
                        await page.keyboard.press('Escape')
                        await chooser.wait_for(state='hidden')
                        assert await case_menu.evaluate("el => el === document.activeElement")
                        await case_menu.click()
                        await page.get_by_role('menuitem',name='Manage case').click()
                        assert await page.locator('#atlasCaseTitle').is_visible()
                        await page.get_by_role('tab',name='Snapshots').click()
                        await page.get_by_placeholder('Before research enrichment').fill('Initial case state')
                        await page.get_by_role('button',name='Create snapshot').click()
                        await page.get_by_text('Initial case state',exact=True).first.wait_for(timeout=10000)
                        await page.locator('#atlasCaseClose').click()
                        await page.get_by_role('button',name='Select all',exact=True).click()
                        await page.get_by_role('button', name='Case', exact=True).click()
                        await page.get_by_role('menuitem',name='Collections').click()
                        await page.get_by_placeholder('Infrastructure cluster').fill('Domain footprint')
                        await page.get_by_role('button',name='Save selected nodes as collection').click()
                        await page.get_by_text('Domain footprint',exact=True).first.wait_for(timeout=10000)
                        await page.get_by_role('tab',name='Sources').click()
                        await page.get_by_placeholder('Document title / archive reference').fill('Research memo')
                        await page.get_by_placeholder('https://...').fill('https://example.org/memo')
                        await page.get_by_role('button',name='Register source').click()
                        await page.get_by_text('Research memo',exact=True).first.wait_for(timeout=10000)
                        await page.get_by_role('tab',name='Report').click()
                        await page.get_by_text('4 entities',exact=False).first.wait_for(timeout=10000)
                        await page.screenshot(path=str(SCREENSHOT),full_page=True)
                        # v0.32.0 — evidence-backed briefing UI preview is read-only.
                        await page.get_by_role('tab',name='Briefings').click()
                        await page.get_by_placeholder('Investigation assessment — November 2026').fill('Northstar investigation briefing')
                        await page.get_by_placeholder('What the available evidence supports and does not support').fill(
                            'The saved investigation records a fictional domain and related entities without verifying ownership.')
                        await page.get_by_placeholder('Known gaps, possible alternative explanations, and confidence constraints').fill(
                            'The example citations are test fixtures and cannot establish real attribution.')
                        await page.get_by_placeholder('A specific observation and qualified interpretation, minimum 20 characters').fill(
                            'The case contains a fictional domain record with an analyst-provided reference.')
                        await page.get_by_role('button',name='Attach selected source').click()
                        await page.get_by_role('button',name='Preview current draft').click()
                        await page.get_by_text('Read-only preview checked').wait_for(timeout=10000)
                        assert client.get(f'/api/projects/{pid}/briefings',headers=auth).json() == []
                        # v0.32.1 — switch to an executive framework, complete required sections,
                        # and verify preview still creates no issued report.
                        await page.get_by_role('combobox',name='Report template').select_option('builtin:executive')
                        await page.get_by_label('Report section: Key judgments').fill(
                            'This fictional investigation supports a bounded, explicitly qualified assessment.')
                        await page.get_by_label('Report section: Operational implications').fill(
                            'A second independently preserved record would reduce the current uncertainty.')
                        await page.get_by_role('button',name='Preview current draft').click()
                        await page.get_by_text('Read-only preview checked').wait_for(timeout=10000)
                        assert client.get(f'/api/projects/{pid}/briefings',headers=auth).json() == []
                        await page.locator('#atlasCaseClose').click()
                        await page.get_by_role('button',name='Delete selected').click()
                        await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='0'",timeout=8000)
                        assert len(client.get(f'/api/projects/{pid}',headers=auth).json()['edges'])==0
                        await page.get_by_role('button', name='Case', exact=True).click()
                        await page.get_by_role('menuitem',name='Snapshots').click()
                        await page.get_by_text('Before deleting 4 nodes',exact=True).first.wait_for(timeout=10000)
                        await page.get_by_role('button',name='Restore…').first.click()
                        await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='4'",timeout=8000)
                        await page.get_by_role('tab',name='Investigation').click()
                        await page.get_by_role('button',name='Delete investigation…').click()
                        await page.get_by_placeholder('Exact investigation name').fill('Case Northstar')
                        await page.get_by_role('button',name='Permanently delete').click()
                        await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='0'",timeout=8000)
                        assert client.get(f'/api/projects/{pid}',headers=auth).status_code==404
                        assert client.get(f'/api/projects/{stay}',headers=auth).status_code==200
                        assert not errors,errors
                        await browser.close()
                        print('PASS browser: snapshots, collections, source register, report, bulk delete, restore, confirmed project delete')
                        print('SCREENSHOT:',SCREENSHOT)
            finally:
                app.dependency_overrides.clear();engine.dispose()
    finally:
        for k,v in old.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v

if __name__=='__main__':asyncio.run(run())
