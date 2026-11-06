"""Chromium end-to-end: suggested duplicates, preview, reviewed merge, reversible undo.

Uses a fresh disposable SQLite DB and a local API server; no provider calls.
"""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from playwright.async_api import async_playwright
from browser_runtime import chromium_launch_kwargs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TOKEN = 'atlas-entity-resolution-browser-test-token-0123456789'


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def call(base, path, method='GET', payload=None, headers=None):
    h={'Accept':'application/json', 'Authorization':'Bearer '+TOKEN, **(headers or {})}
    if payload is not None: h['Content-Type']='application/json'
    req=Request(base+path,method=method,headers=h,
                data=json.dumps(payload).encode() if payload is not None else None)
    with urlopen(req,timeout=10) as r:
        return json.loads(r.read())


async def run():
    with tempfile.TemporaryDirectory() as folder:
        base='http://127.0.0.1:'+str(free_port())
        env={**os.environ, 'DATABASE_URL':f'sqlite:///{folder}/resolution.db',
             'ATLAS_API_TOKEN':TOKEN,'ATLAS_REQUIRE_TOKEN':'1',
             'ATLAS_ACCESS_MODE':'legacy','ATLAS_MONITORING_ENABLED':'0', 'ATLAS_AI_PROVIDER':'off'}
        migration=subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,
                                  capture_output=True,text=True,timeout=40)
        assert migration.returncode==0,migration.stderr
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1',
                  '--port',base.rsplit(':',1)[1]],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(80):
                try:
                    with urlopen(base+'/api/health',timeout=.4):break
                except Exception:await asyncio.sleep(.12)
            else:raise AssertionError('Server failed to start')
            pid=call(base,'/api/projects',method='POST',payload={'title':'Reversal Demo'})['id']
            graph={'title':'Reversal Demo','version':1,'nodes':[
                  {'id':'d1','type':'Domain','label':'example.org','citation':'Registry document'},
                  {'id':'d2','type':'Domain','label':'EXAMPLE.ORG.','citation':'DNS capture'},
                  {'id':'company','type':'Organization','label':'Example Company'}],
                  'edges':[{'id':'e1','source':'company','target':'d2','label':'published domain',
                            'confidence':'Documented','citation':'Certificate record'}], 'history':[]}
            assert call(base,f'/api/projects/{pid}',method='PUT',payload=graph)['version']==2
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True,**chromium_launch_kwargs(),
                           args=['--no-sandbox','--disable-dev-shm-usage'])
                page=await browser.new_page(viewport={'width':1500,'height':900})
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                async def bridge(path,options):
                    def req():
                        data=options.get('body')
                        request=Request(base+path,method=options.get('method','GET'),
                            data=data.encode() if data else None,
                            headers=options.get('headers') or {})
                        try:
                            with urlopen(request,timeout=10) as r:
                                return {'status':r.status,'payload':json.loads(r.read())}
                        except HTTPError as error:
                            return {'status':error.code,'payload':json.loads(error.read())}
                    return await asyncio.to_thread(req)
                await page.expose_function('bridgeFetch',bridge)
                html=(ROOT/'app/static/index.html').read_text()
                script="""<script>window.fetch=async(path,opts={})=>{
                    const reply=await window.bridgeFetch(path,opts);
                    return {status:reply.status,ok:reply.status<400,json:async()=>reply.payload};
                };</script>"""
                await page.set_content(html.replace('<head>','<head>'+script),wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='3'",timeout=10000)
                await page.locator('.atlas-intel-trigger').click()
                await page.locator('.atlas-intel-tab').filter(has_text='Resolve entities').click()
                await page.locator('#intelResolutionCandidates').get_by_text('Matching normalized value',exact=False).wait_for(timeout=9000)
                await page.locator('#intelResolutionCandidates').get_by_role('button',name='Review pair').click()
                await page.locator('#intelResolutionConfirm').wait_for(timeout=9000)
                assert 'Certificate record' in await page.locator('#intelResolutionPreview').inner_text() or \
                       await page.locator('#intelResolutionPreview details').count()==1
                await page.locator('#intelResolutionReason').fill('The two domains are duplicate normalized DNS names; original citations were reviewed.')
                await page.locator('#intelResolutionConfirm').check()
                await page.get_by_role('button',name='Apply reviewed merge').click()
                await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='2'",timeout=10000)
                await page.locator('#intelResolutionHistory').get_by_role('button',name='Undo merge').wait_for(timeout=10000)
                await page.locator('#intelResolutionHistory').get_by_role('button',name='Inspect original evidence').click()
                await page.locator('#intelResolutionHistory').get_by_text('Original citation: DNS capture').wait_for(timeout=9000)
                merged=call(base,f'/api/projects/{pid}')
                assert merged['version']==3 and len(merged['nodes'])==2
                assert next(e for e in merged['edges'] if e['id']=='e1')['target']=='d1'
                page.on('dialog',lambda d:asyncio.create_task(d.accept()))
                await page.locator('#intelResolutionHistory').get_by_role('button',name='Undo merge').click()
                await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='3'",timeout=10000)
                restored=call(base,f'/api/projects/{pid}')
                assert restored['version']==4 and len(restored['nodes'])==3
                assert next(e for e in restored['edges'] if e['id']=='e1')['target']=='d2'
                await page.locator('#intelResolutionHistory').get_by_text('Reversed',exact=False).wait_for(timeout=9000)
                assert not errors, errors
                await page.wait_for_timeout(150)
                await browser.close()
            print('PASS Entity Resolution: suggestion, preview, evidence, approval, merge, and undo in Chromium')
        finally:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired:server.kill();server.wait()


if __name__ == '__main__':
    asyncio.run(run())
