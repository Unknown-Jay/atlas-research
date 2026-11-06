"""v0.26 headless Chromium smoke against real temporary Atlas FastAPI/SQLite.
Intercepts only public-provider batch responses, never makes live outbound lookups.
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
from playwright.async_api import async_playwright
from browser_runtime import chromium_launch_kwargs, screenshot_target

ROOT=Path(__file__).resolve().parents[1]
TOKEN='atlas-advanced-temporary-browser-token-1234567890'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]


async def main():
    with tempfile.TemporaryDirectory() as root:
        port=free_port()
        env={**os.environ,'DATABASE_URL':f'sqlite:///{root}/advanced.db',
             'ATLAS_API_TOKEN':TOKEN,'ATLAS_REQUIRE_TOKEN':'1'}
        mig=subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,text=True,capture_output=True)
        assert mig.returncode==0,mig.stderr
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            base=f'http://127.0.0.1:{port}'
            for _ in range(80):
                try:
                    with urlopen(base+'/api/health',timeout=.4) as r:
                        if r.status==200:break
                except Exception:await asyncio.sleep(.15)
            else:raise AssertionError('Server failed to start')
            def request(path,method='GET',payload=None):
                body=json.dumps(payload).encode() if payload is not None else None
                req=Request(base+path,method=method,data=body,headers={'Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'})
                with urlopen(req,timeout=10) as response:return json.loads(response.read())
            case=request('/api/projects','POST',{'title':'Advanced Research Test'})
            pid=case['id']
            graph={'title':'Advanced Research Test','version':1,'nodes':[
                {'id':'org1','type':'Organization','label':'Example Foundation','x':-100,'y':0},
                {'id':'org2','type':'Organization','label':'EXAMPLE Foundation','x':150,'y':20},
                {'id':'ip1','type':'IP Address','label':'8.8.8.8','x':0,'y':200}],
                'edges':[{'id':'e1','source':'org1','target':'ip1','label':'Associated network','confidence':'Documented'}]}
            request(f'/api/projects/{pid}','PUT',graph)
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True,**chromium_launch_kwargs(),args=['--no-sandbox'])
                page=await browser.new_page(viewport={'width':1440,'height':900})
                errors=[]
                page.on('pageerror',lambda err:errors.append(str(err)))
                async def bridged(path,opts):
                    if path.endswith('/investigation/bulk-preview'):
                        b=json.loads(opts.get('body') or '{}')
                        assert b['projectVersion']==2
                        assert b['requests']==[{'entityId':'ip1','provider':'ripestat'}]
                        return {'status':200,'payload':{
                            'projectId':pid,'version':2,'totalFindings':1,'results':[
                                {'entityId':'ip1','entityLabel':'8.8.8.8','provider':'ripestat','status':'found',
                                 'findings':[{'type':'Dataset','label':'AS15169','relation':'observed announcing ASN','sourceUrl':'https://stat.ripe.net/AS15169','citation':'RIPEstat origin observation','notes':'Routing is not ownership','confidence':'Documented'}],
                                 'notice':'Analyst review only','error':None}]}}
                    def req():
                        body=opts.get('body')
                        headers=opts.get('headers') or {}
                        request_obj=Request(base+path,method=opts.get('method','GET'),data=body.encode() if body else None,headers=headers)
                        try:
                            with urlopen(request_obj,timeout=10) as response:return {'status':response.status,'payload':json.loads(response.read())}
                        except HTTPError as err:return {'status':err.code,'payload':json.loads(err.read())}
                    return await asyncio.to_thread(req)
                await page.expose_function('bridgeFetch',bridged)
                inject='''<script>window.fetch=async(path,opts={})=>{const r=await window.bridgeFetch(path,opts);return {ok:r.status<400,status:r.status,json:async()=>r.payload};};</script>'''
                html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+inject)
                await page.set_content(html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=12000)
                assert await page.locator('#nodeCount').inner_text()=='3'
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Advanced Investigation').click()
                await page.locator('.atlas-adv-panel').wait_for()
                await page.locator('.atlas-adv-search input').fill('Example Foundation')
                await page.locator('.atlas-adv-search button').click()
                await page.wait_for_function("document.querySelector('#advStatus').textContent.includes('Found 2 entities')")
                await page.locator('[data-advtab=resolution]').click()
                await page.wait_for_function("document.querySelector('#advStatus').textContent.includes('candidate pairs')")
                assert 'Matching typed value or name' in await page.locator('#advBody').inner_text()
                await page.locator('[data-advtab=quality]').click()
                await page.wait_for_function("document.querySelector('#advStatus').textContent.includes('metadata flags')")
                assert 'documented without source' in (await page.locator('#advBody').inner_text()).lower()
                await page.screenshot(path=str(screenshot_target('Atlas_v0_26_advanced_investigation_preview.png')),full_page=True)
                await page.locator('#advClose').click()
                await page.locator('#entityList .entitybutton').filter(has_text='8.8.8.8').click()
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Advanced Investigation').click()
                await page.locator('[data-advtab=bulk]').click()
                await page.locator('.atlas-adv-bulk button[type=submit]').click()
                await page.wait_for_function("document.querySelector('#advStatus').textContent.includes('Nothing has been imported')",timeout=12000)
                assert await page.locator('#edgeCount').inner_text()=='1'
                await page.locator('.atlas-adv-record button').filter(has_text='Review these findings').click()
                await page.locator('.transformitem').first.wait_for()
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='2'",timeout=12000)
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=12000)
                stored=request(f'/api/projects/{pid}')
                assert len(stored['edges'])==2
                assert stored['edges'][1]['citation']=='RIPEstat origin observation'
                assert not errors, errors
                await browser.close()
        finally:
            server.terminate()
            try:server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill();server.wait()
    print('PASS: Advanced Investigation search, candidate review, evidence flags, reviewed bulk import, persistence, no JS errors')

if __name__=='__main__':asyncio.run(main())
