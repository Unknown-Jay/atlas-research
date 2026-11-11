"""v0.31.2 isolated Chromium smoke: search, evidence filter, saved view, read-only preview.

Uses a migrated disposable SQLite database and an isolated local API. No provider calls.
"""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.async_api import async_playwright, expect
from browser_runtime import chromium_launch_kwargs

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
TOKEN='atlas-graph-views-browser-token-0123456789'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]


def call(base,path,method='GET',payload=None):
    headers={'Authorization':'Bearer '+TOKEN}
    body=None
    if payload is not None:
        headers['Content-Type']='application/json'
        body=json.dumps(payload).encode()
    with urlopen(Request(base+path,method=method,headers=headers,data=body),timeout=12) as response:
        return json.loads(response.read())


async def run():
    with tempfile.TemporaryDirectory() as workspace:
        port=free_port();base=f'http://127.0.0.1:{port}'
        env={**os.environ,'DATABASE_URL':f'sqlite:///{workspace}/views.sqlite3',
             'ATLAS_ACCESS_MODE':'legacy','ATLAS_REQUIRE_TOKEN':'1','ATLAS_API_TOKEN':TOKEN,
             'ATLAS_MONITORING_ENABLED':'0','ATLAS_AI_PROVIDER':'off'}
        migrated=subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,
                                capture_output=True,text=True,timeout=50)
        assert migrated.returncode==0,migrated.stderr
        process=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1',
                                  '--port',str(port)],cwd=ROOT,env=env,
                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    with urlopen(base+'/api/health',timeout=.4):break
                except Exception:await asyncio.sleep(.15)
            else:raise AssertionError('Disposable Atlas did not become ready')
            pid=call(base,'/api/projects','POST',{'title':'Graph View Browser Case'})['id']
            graph={'title':'Graph View Browser Case','version':1,'nodes':[
                 {'id':'a','type':'Domain','label':'example.org','x':-130,'y':0},
                 {'id':'b','type':'Organization','label':'Example Company','x':130,'y':0},
                 {'id':'c','type':'Domain','label':'other.example','x':0,'y':150}],
                 'edges':[{'id':'ab','source':'a','target':'b','label':'registered by',
                           'confidence':'Documented','citation':'Public registry record'},
                          {'id':'ac','source':'a','target':'c','label':'similar name',
                           'confidence':'Unverified'}]}
            assert call(base,f'/api/projects/{pid}','PUT',graph)['version']==2
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True,**chromium_launch_kwargs(),
                            args=['--no-sandbox','--disable-dev-shm-usage'])
                try:
                    page=await browser.new_page(viewport={'width':1440,'height':950})
                    errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    async def bridge(path,options=None):
                        options=options or {}
                        def do():
                            data=options.get('body')
                            request=Request(base+path,method=options.get('method','GET'),
                                            data=data.encode() if data else None,
                                            headers=dict(options.get('headers') or {}))
                            try:
                                with urlopen(request,timeout=15) as response:
                                    return {'status':response.status,'payload':json.loads(response.read())}
                            except HTTPError as exc:
                                return {'status':exc.code,'payload':json.loads(exc.read())}
                        return await asyncio.to_thread(do)
                    await page.expose_function('bridgeFetch',bridge)
                    fetch_bridge="""<script>window.fetch=async(path,opts={})=>{
                       const res=await window.bridgeFetch(path,opts);
                       return {status:res.status,ok:res.status<400,json:async()=>res.payload};
                    };</script>"""
                    html=(ROOT/'app/static/index.html').read_text(encoding='utf-8')
                    await page.set_content(html.replace('<head>','<head>'+fetch_bridge),wait_until='load')
                    await page.locator('#atlasTokenField').fill(TOKEN)
                    await page.locator('#atlasConnect').click()
                    await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='3'",timeout=12000)
                    await page.locator('.atlas-menu-button').filter(has_text='Graph').click()
                    await page.get_by_role('menuitem',name='Advanced Search · Saved Views').click()
                    await page.locator('#atlasGraphViews').wait_for(state='visible',timeout=9000)
                    await page.locator('#atlasViewsRelationshipText').fill('registered')
                    await page.locator('#atlasViewsEvidence').select_option('documented')
                    await page.locator('#atlasViewsSearch').click()
                    await page.wait_for_function("document.querySelector('#atlasViewsStatus')?.textContent?.startsWith('2 entities, 1 relationships')",timeout=12000)
                    assert await page.locator('#atlasViewsResults .atlas-views-node').count()==2
                    assert 'Public registry record' in await page.locator('#atlasViewsResults').inner_text()
                    await page.locator('#atlasViewsName').fill('Documented ownership candidates')
                    await page.locator('#atlasViewsSave').click()
                    await page.wait_for_function("document.querySelector('#atlasViewsStatus')?.textContent?.includes('Saved view Documented')",timeout=12000)
                    saved=call(base,f'/api/projects/{pid}/graph-views')
                    assert len(saved)==1 and saved[0]['filters']['evidence']=='documented'
                    await page.locator('#atlasViewsSaved').select_option(saved[0]['id'])
                    await page.wait_for_function("document.querySelector('#atlasViewsStatus')?.textContent?.startsWith('2 entities, 1 relationships')",timeout=12000)
                    assert await page.locator('#atlasViewsResults .atlas-views-node').count()==2
                    await page.locator('#atlasViewsResults .atlas-views-node').first.click()
                    assert (await page.locator('#atlasViewsStatus').inner_text()).startswith('Selected ')
                    assert call(base,f'/api/projects/{pid}')['version']==2
                    await page.locator('#atlasViewsClose').click()
                    graph_menu = page.get_by_role('button', name='Graph', exact=True)
                    await graph_menu.click()
                    await page.get_by_role('menuitem', name='Name group…').click()
                    await expect(page.locator('#atlasHubSave')).to_be_enabled(timeout=12000)
                    await page.locator('#atlasHubName').fill('Hosting infrastructure')
                    await page.locator('#atlasHubSave').click()
                    await expect(page.locator('#atlasHubAnnotationStatus')).to_have_text('Hub saved.', timeout=12000)
                    await page.locator('#atlasHubSize').fill('26')
                    await page.locator('#atlasHubSave').click()
                    await expect(page.locator('#atlasHubAnnotationStatus')).to_have_text('Hub saved.', timeout=12000)
                    hubs = call(base, f'/api/projects/{pid}/graph-views/{saved[0]["id"]}/hubs')
                    assert len(hubs) == 1 and hubs[0]['labelSize'] == 26
                    await page.locator('#atlasHubDone').click()
                    await graph_menu.click()
                    await page.get_by_role('menuitem', name='Advanced Search · Saved Views').click()
                    status = page.locator('#atlasViewsStatus')
                    await expect(status).to_have_text('Choose filters and search.', timeout=12000)
                    await page.locator('#atlasViewsSaved').select_option(saved[0]['id'])
                    await expect(status).to_have_text('2 entities, 1 relationships. No graph changes.', timeout=12000)
                    page.on('dialog',lambda dlg:asyncio.create_task(dlg.accept()))
                    await page.locator('#atlasViewsDelete').click()
                    await page.wait_for_function("document.querySelector('#atlasViewsStatus')?.textContent?.includes('deleted')",timeout=12000)
                    assert call(base,f'/api/projects/{pid}/graph-views')==[]
                    assert call(base,f'/api/projects/{pid}')['version']==2
                    assert not errors,errors
                finally:
                    await browser.close()
            print('PASS Graph Views: evidence-filtered search, read-only SVG, saved filter, reload, delete and unchanged graph')
        finally:
            process.terminate()
            try:process.wait(timeout=6)
            except subprocess.TimeoutExpired:process.kill();process.wait()


if __name__=='__main__':asyncio.run(run())
