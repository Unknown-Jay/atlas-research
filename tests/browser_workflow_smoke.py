"""Optional Chromium smoke test against in-process FastAPI and a temporary SQLite DB.

Uses simulated public-provider results; never calls external APIs. Run with:
  python tests/browser_workflow_smoke.py
"""
import asyncio
import os
from pathlib import Path
import tempfile
import shutil
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.async_api import async_playwright
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app import workflows

ROOT=Path(__file__).resolve().parents[1]
PREVIEW=Path(os.environ.get('ATLAS_WORKFLOW_SCREENSHOT', str(Path(tempfile.gettempdir())/'atlas_v016_workflow_preview.png')))


async def run():
    old_require=os.environ.get('ATLAS_REQUIRE_TOKEN')
    old_token=os.environ.get('ATLAS_API_TOKEN')
    token='test-research-workflow-token-very-long'
    os.environ['ATLAS_REQUIRE_TOKEN']='1'
    os.environ['ATLAS_API_TOKEN']=token
    with tempfile.TemporaryDirectory() as folder:
        engine=create_engine(f'sqlite:///{folder}/workflow-browser.db',connect_args={'check_same_thread':False})
        Base.metadata.create_all(engine)
        factory=sessionmaker(bind=engine,expire_on_commit=False)
        def override():
            with factory() as session:yield session
        app.dependency_overrides[get_db]=override
        original=workflows.execute_step
        async def fake_provider(step,label):
            await asyncio.sleep(.07)
            return {'provider':step.upper(), 'findings':[{'type':'Domain','label':f'{step}.research.test',
                  'relation':f'{step} observed record','sourceUrl':f'https://example.org/evidence/{step}',
                  'citation':f'Simulated public {step} source','notes':'Observed metadata; no attribution.'}]}
        workflows.execute_step=fake_provider
        workflows.PROVIDER_TIMES.clear()
        try:
            with TestClient(app) as client:
                assert client.get('/api/projects').status_code==401
                auth={'Authorization':'Bearer '+token}
                created=client.post('/api/projects',headers=auth,json={'title':'Workflow Demonstration'}).json()
                pid=created['id']
                data={'version':1,'title':'Workflow Demonstration','nodes':[
                    {'id':'domain-1','label':'example.org','type':'Domain','x':0,'y':0}],
                    'edges':[],'history':[]}
                assert client.put(f'/api/projects/{pid}',headers=auth,json=data).status_code==200
                async with async_playwright() as pw:
                    chromium=os.environ.get('ATLAS_TEST_CHROMIUM') or (shutil.which('chromium') if sys.platform.startswith('linux') else None)
                    opts={'executable_path':chromium} if chromium else {}
                    browser=await pw.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'],**opts)
                    page=await browser.new_page(viewport={'width':1600,'height':990},device_scale_factor=1)
                    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    async def bridged(path,opts):
                        def fetch_sync():
                            resp=client.request(opts.get('method','GET'),path,headers=opts.get('headers',{}),
                                content=opts.get('body'))
                            try:payload=resp.json()
                            except Exception:payload={}
                            return {'status':resp.status_code,'payload':payload}
                        return await asyncio.to_thread(fetch_sync)
                    await page.expose_function('bridgeFetch',bridged)
                    bridge="""<script>window.fetch=async(path,opts={})=>{
                      const response=await window.bridgeFetch(path,opts);
                      return {status:response.status,ok:response.status<400,json:async()=>response.payload};
                    };</script>"""
                    html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge,1)
                    await page.set_content(html,wait_until='load')
                    await page.locator('#atlasTokenField').fill(token)
                    await page.locator('#atlasConnect').click()
                    await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='1'",timeout=7000)
                    await page.locator('.atlas-menu-button').filter(has_text='Workflows').click()
                    await page.get_by_role('menuitem',name='Open workflow engine').click()
                    await page.locator('#wfTitle').wait_for()
                    assert await page.locator('#wfTemplate option').count()==5
                    await page.locator('#wfTemplate').select_option('domain-footprint')
                    await page.locator('#wfEntities input').first.check()
                    await page.locator('#wfStart').click()
                    await page.wait_for_function("document.querySelector('#wfDetail')?.innerText.includes('awaiting_review')",timeout=12000)
                    assert await page.locator('.atlas-wf-finding').count()==4
                    await page.screenshot(path=str(PREVIEW),full_page=True)
                    assert client.get(f'/api/projects/{pid}',headers=auth).json()['version']==2
                    await page.locator('.atlas-wf-finding input').first.check()
                    await page.get_by_role('button',name='Import approved findings').click()
                    await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='2'",timeout=8000)
                    assert client.get(f'/api/projects/{pid}',headers=auth).json()['version']==3
                    assert len(client.get(f'/api/projects/{pid}',headers=auth).json()['edges'])==1
                    await page.locator('#wfClose').click()
                    await page.locator('.atlas-menu-button').filter(has_text='Tools').click()
                    await page.get_by_role('menuitem',name='Command center · Floating').click()
                    await page.locator('#opsInput').fill('workflow list')
                    await page.locator('#opsForm button[type=submit]').click()
                    await page.locator('#wfTitle').wait_for()
                    assert not errors,errors
                    await browser.close()
                print('PASS v0.16 browser: menu, job execution, approval, persisted graph, console integration, auth')
                print('SCREENSHOT', PREVIEW)
        finally:
            workflows.execute_step=original
            app.dependency_overrides.clear()
            engine.dispose()
    if old_require is None:os.environ.pop('ATLAS_REQUIRE_TOKEN',None)
    else:os.environ['ATLAS_REQUIRE_TOKEN']=old_require
    if old_token is None:os.environ.pop('ATLAS_API_TOKEN',None)
    else:os.environ['ATLAS_API_TOKEN']=old_token

if __name__=='__main__':asyncio.run(run())
