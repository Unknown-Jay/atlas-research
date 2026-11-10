"""v0.31.0 browser smoke: connected stages, saved DAG, review-only execution.

Uses real migrated local API for graph, validation and workflow saving; mocks only
external-provider execution so CI cannot contact external services or spend credits.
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
from urllib.request import Request,urlopen

from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError
from browser_runtime import chromium_launch_kwargs

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
TOKEN='visual-workflow-browser-token-abcdefghijklmnopqrstuvwxyz'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));return sock.getsockname()[1]


def request(base,path,method='GET',payload=None):
    headers={'Authorization':'Bearer '+TOKEN,'Accept':'application/json'}
    if payload is not None:headers['Content-Type']='application/json'
    with urlopen(Request(base+path,method=method,headers=headers,
        data=json.dumps(payload).encode() if payload is not None else None),timeout=10) as response:
        return json.loads(response.read())


async def run():
    with tempfile.TemporaryDirectory() as folder:
        port=free_port();base=f'http://127.0.0.1:{port}'
        env={**os.environ,'DATABASE_URL':f'sqlite:///{folder}/visual.sqlite3',
             'ATLAS_REQUIRE_TOKEN':'1','ATLAS_API_TOKEN':TOKEN,'ATLAS_ACCESS_MODE':'legacy',
             'ATLAS_MONITORING_ENABLED':'0','ATLAS_AI_PROVIDER':'off'}
        migration=subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,
                                 capture_output=True,text=True,timeout=50)
        assert migration.returncode==0,migration.stderr
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1',
            '--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(85):
                try:
                    with urlopen(base+'/api/health',timeout=.3):break
                except Exception:await asyncio.sleep(.13)
            else:raise AssertionError('Local Atlas API did not start')
            pid=request(base,'/api/projects','POST',{'title':'Workflow Builder browser test'})['id']
            graph={'title':'Workflow Builder browser test','version':1,'nodes':[
                {'id':'domain','type':'Domain','label':'example.org'}], 'edges':[]}
            assert request(base,f'/api/projects/{pid}','PUT',graph)['version']==2
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True,**chromium_launch_kwargs(),
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=await browser.new_page(viewport={'width':1500,'height':940})
                errors=[];calls=[];plan_responses=[]
                page.on('pageerror',lambda exc:errors.append(str(exc)))
                async def bridge(path,options):
                    if '/visual-workflows/' in path and path.endswith('/execute'):
                        body=json.loads(options.get('body') or '{}');calls.append(body)
                        assert body['nodeId']=='domain' and body['projectVersion']==2
                        return {'status':200,'payload':{'id':'browser-simulated-run','workflowId':'browser-flow',
                            'seedId':'domain','projectVersion':2,'providerCalls':2,'findingCount':2,
                            'graphModified':False,'reviewRequired':True,
                            'notice':'Results retain source parents.',
                            'stages':[
                              {'id':'s1','transformId':'rdap','source':'seed','status':'completed',
                               'inputCount':1,'findingCount':1,'findings':[
                                {'type':'Organization','label':'Registry Example Ltd','relation':'registrar candidate',
                                 'parentStep':'seed','parentType':'Domain','parentLabel':'example.org',
                                 'parentNodeId':'domain','sourceUrl':'https://example.org/rdap',
                                 'citation':'Public registry evidence','confidence':'Unverified'}]},
                              {'id':'s2','transformId':'gleif','source':'s1','status':'completed',
                               'inputCount':1,'findingCount':1,'findings':[
                                {'type':'Organization','label':'Legal Example Ltd','relation':'possible legal record',
                                 'parentStep':'s1','parentType':'Organization','parentLabel':'Registry Example Ltd',
                                 'parentNodeId':None,'sourceUrl':'https://example.org/lei',
                                 'citation':'Legal registry evidence','confidence':'Unverified'}]}]}}
                    def call():
                        content=options.get('body')
                        req=Request(base+path,method=options.get('method','GET'),
                            data=content.encode() if content else None,headers=options.get('headers') or {})
                        try:
                            with urlopen(req,timeout=10) as resp:
                                return {'status':resp.status,'payload':json.loads(resp.read())}
                        except HTTPError as exc:
                            return {'status':exc.code,'payload':json.loads(exc.read())}
                    result=await asyncio.to_thread(call)
                    if path.endswith('/visual-workflows/plan'):
                        detail=result['payload'].get('detail') if isinstance(result['payload'],dict) else None
                        plan_responses.append((result['status'],detail))
                    return result
                await page.expose_function('bridgeFetch',bridge)
                script="""<script>window.fetch=async(path,opts={})=>{
                    const r=await window.bridgeFetch(path,opts);
                    return {status:r.status,ok:r.status<400,json:async()=>r.payload};
                    };</script>"""
                html=(ROOT/'app/static/index.html').read_text()
                await page.set_content(html.replace('<head>','<head>'+script),wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='1'",timeout=10000)
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Visual Workflow Builder').click()
                await page.locator('#atlasVisualWorkflow').wait_for(state='visible',timeout=8000)
                await page.locator('#atlasFlowName').fill('Example registry chain')
                await page.locator('#atlasFlowAdd').click()
                first = page.locator('.atlas-flow-card').nth(0)
                await first.locator('select').nth(1).select_option('rdap')

                await page.locator('#atlasFlowAdd').click()
                second = page.locator('.atlas-flow-card').nth(1)
                await second.locator('select').nth(0).select_option('s1')
                await second.locator('select').nth(1).select_option('gleif')

                # Ensure the workflow has a name before validation.
                await page.locator('#atlasFlowName').fill(
                    'Visual Workflow Browser Smoke Test'
                )

                assert await page.locator('#atlasFlowName').input_value() == (
                    'Visual Workflow Browser Smoke Test'
                )

                # Validate the two-stage workflow.
                await page.locator('#atlasFlowPreview').click()

                # Await either the actual validation result or an explicit failure.
                # A fixed text-only wait hides useful HTTP/validation diagnostics.                

                await page.locator('#atlasFlowPreview').click()
                # Await either the actual validation result or an explicit failure.
                # A fixed text-only wait hides useful HTTP/validation diagnostics.
                async def plan_diagnostics():
                    message=await page.locator('#atlasFlowMessage').inner_text()
                    stages=await page.locator('.atlas-flow-card').evaluate_all(
                        '(cards) => cards.map(c => Array.from(c.querySelectorAll("select"), s => s.value))')
                    return (f'message={message!r}; stages={stages!r}; '
                            f'plan_responses={plan_responses!r}; browser_errors={errors!r}')
                try:
                    await page.wait_for_function('''() => {
                        const message=document.querySelector('#atlasFlowMessage')?.textContent || '';
                        return message.includes('Valid plan · 2 stages') ||
                               message.startsWith('Workflow plan failed:');
                    }''',timeout=20000)
                except PlaywrightTimeoutError as exc:
                    raise AssertionError('Workflow plan did not finish: '+await plan_diagnostics()) from exc
                message=await page.locator('#atlasFlowMessage').inner_text()
                assert 'Valid plan · 2 stages' in message, (
                    'Workflow validation failed: '+await plan_diagnostics())
                await page.locator('#atlasFlowSave').click()
                await page.get_by_text('Saved workflow v1',exact=False).wait_for(timeout=9000)
                flows=request(base,f'/api/projects/{pid}/visual-workflows')
                assert len(flows)==1 and flows[0]['steps'][1]['source']=='s1'
                await page.locator('#atlasFlowExecute').click()
                await page.get_by_text('Legal Example Ltd',exact=False).wait_for(timeout=9000)
                assert 'Registry Example Ltd' in await page.locator('#atlasFlowResults').inner_text()
                assert request(base,f'/api/projects/{pid}')['version']==2
                await page.get_by_role('button',name='Review 1 direct finding(s)').click()
                assert 'Public registry evidence' in await page.locator('#transformBody').inner_text()
                assert 'Legal Example Ltd' not in await page.locator('#transformBody').inner_text()
                assert calls and not errors, errors
                await browser.close()
            print('PASS: visual workflow design, typed branching, saved plan, review-only execution, safe direct import eligibility')
        finally:
            server.terminate()
            try:server.wait(timeout=5)
            except subprocess.TimeoutExpired:server.kill();server.wait()


if __name__=='__main__':asyncio.run(run())
