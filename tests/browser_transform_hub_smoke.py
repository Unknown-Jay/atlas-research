"""v0.30.9 Chromium smoke: real local Atlas UI/catalog, simulated provider result.

A fetch bridge mocks only the outbound provider-result endpoint to keep CI
completely offline; backend authorization and adapter dispatch are covered by
unit/API regression tests. Uses a disposable migrated database.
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

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
TOKEN='atlas-transform-hub-browser-test-token-abcdefghijklmnop'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]


def request(base,path,method='GET',payload=None):
    headers={'Authorization':'Bearer '+TOKEN,'Accept':'application/json'}
    if payload is not None:headers['Content-Type']='application/json'
    with urlopen(Request(base+path,method=method,headers=headers,
                   data=json.dumps(payload).encode() if payload is not None else None),timeout=10) as response:
        return json.loads(response.read())


async def run(*, corporate_structure=False, sanctions_history=False):
    transform_id = 'gleif_corporate_structure' if corporate_structure else 'gleif'
    transform_name = 'GLEIF corporate structure' if corporate_structure else 'GLEIF legal entities'
    citation = 'Mock GLEIF Level 2 parent record' if corporate_structure else 'Mock legal registry record'
    finding = {
        'type': 'Organization', 'label': 'Example Legal Entity', 'relation': 'candidate LEI record',
        'sourceUrl': 'https://example.org/citation', 'citation': citation, 'notes': 'Candidate; check LEI',
        'confidence': 'Unverified',
    }
    if corporate_structure:
        finding.update(label='LEI: HWUPKR0MPOU8FGXBT394', externalId='lei:HWUPKR0MPOU8FGXBT394',
                       relation='GLEIF reported direct accounting consolidating parent')
    if sanctions_history:
        transform_id = 'opensanctions_designation_history'
        transform_name = 'OpenSanctions candidate designation history'
        citation = 'Mock OpenSanctions designation source'
        finding.update(type='Dataset', label='OpenSanctions designation ofac-test000001',
                       citation=citation, externalId='ofac-test000001',
                       relation='provider-reported designation for the candidate record',
                       notes='Authority: example authority. Listed: 2020-01-01.')
    with tempfile.TemporaryDirectory() as folder:
        base=f'http://127.0.0.1:{free_port()}'
        env={**os.environ,'DATABASE_URL':f'sqlite:///{folder}/hub.sqlite3',
             'ATLAS_API_TOKEN':TOKEN,'ATLAS_REQUIRE_TOKEN':'1',
             'ATLAS_ACCESS_MODE':'legacy','ATLAS_MONITORING_ENABLED':'0','ATLAS_AI_PROVIDER':'off'}
        if sanctions_history:
            env.update(ATLAS_OPENSANCTIONS_API_KEY='offline-browser-fixture',
                       ATLAS_ALLOW_BILLABLE_LOOKUPS='1')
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
            else:raise AssertionError('Atlas API did not start')
            pid=request(base,'/api/projects',method='POST',payload={'title':'Hub demonstration'})['id']
            graph={'title':'Hub demonstration','version':1,'nodes':[
                {'id':'company','type':'Organization','label':'Example Research Company'},
                {'id':'domain','type':'Domain','label':'example.org'}], 'edges':[]}
            if corporate_structure:
                graph['nodes'][0]['externalId'] = 'lei:5493004QI6E3PJNCEB09'
            if sanctions_history:
                graph['nodes'][0].update(type='Dataset', label='OpenSanctions candidate NK-test000001')
            assert request(base,f'/api/projects/{pid}',method='PUT',payload=graph)['version']==2
            assert len(request(base,'/api/transforms/hub')['transforms'])>=12
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True,**chromium_launch_kwargs(),
                                  args=['--no-sandbox','--disable-dev-shm-usage'])
                page=await browser.new_page(viewport={'width':1480,'height':920})
                errors=[];lookups=[]
                page.on('pageerror',lambda exc:errors.append(str(exc)))

                async def bridge(path,options):
                    if path.endswith('/transforms/hub/execute'):
                        payload=json.loads(options.get('body') or '{}')
                        lookups.append(payload)
                        assert payload['transformId']==transform_id and payload['nodeId']=='company'
                        assert payload['projectVersion']==2 and payload['allowPaid'] is sanctions_history
                        return {'status':200,'payload':{
                            'transformId':transform_id,'provider':'Simulated provider result',
                            'subject':'Example Research Company','status':'found',
                            'findings':[finding], 'findingCount':1,
                            'followUpPreviews': ([{'findingIndex': 0, 'transformId': transform_id,
                                                   'name': transform_name, 'provider': 'gleif',
                                                   'cost': 'public', 'maxRequests': 3,
                                                   'reason': 'Inspect the reported parent LEI.'}]
                                                 if corporate_structure else []),
                            'checkedAt':'2026-11-07T12:00:00+00:00','graphModified':False,
                            'notice':'Mock source for browser UI test','reviewRequired':True}}
                    def call():
                        data=options.get('body')
                        req=Request(base+path,method=options.get('method','GET'),
                                    data=data.encode() if data else None,
                                    headers=options.get('headers') or {})
                        try:
                            with urlopen(req,timeout=10) as result:
                                return {'status':result.status,'payload':json.loads(result.read())}
                        except HTTPError as exc:
                            return {'status':exc.code,'payload':json.loads(exc.read())}
                    return await asyncio.to_thread(call)
                await page.expose_function('bridgeFetch',bridge)
                script="""<script>window.fetch=async(path,opts={})=>{
                  const response=await window.bridgeFetch(path,opts);
                  return {status:response.status,ok:response.status<400,json:async()=>response.payload};
                };</script>"""
                html=(ROOT/'app/static/index.html').read_text()
                await page.set_content(html.replace('<head>','<head>'+script),wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='2'",timeout=10000)
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Transform Hub · installed adapters').click()
                await page.locator('#atlasTransformHub').wait_for(state='visible',timeout=9000)
                # v0.36.5: the full catalogue is visible before a node is chosen.
                # The compatible-node selector only appears after choosing a transform.
                await page.locator('#atlasHubCategory').wait_for(state='visible')
                await page.locator('#atlasHubAvailable').get_by_role(
                    'button', name=transform_name, exact=False
                ).click()
                await page.locator('#atlasHubNode').wait_for(state='visible')
                diagnostics = page.locator('#atlasHubDiagnostics')
                assert 'Configuration:' in await diagnostics.inner_text()
                assert 'Last observed lookup:' in await diagnostics.inner_text()
                await page.get_by_role('button', name='Refresh diagnostics').click()
                await page.get_by_text('Diagnostics refreshed without contacting providers.').wait_for()
                assert not lookups
                await page.locator('#atlasHubNode').select_option('company')
                if sanctions_history:
                    assert await page.locator('#atlasHubRun').is_disabled()
                    await page.locator('#atlasHubPaid').check()
                assert not await page.locator('#atlasHubRun').is_disabled()
                await page.locator('#atlasHubRun').click()
                await page.locator('#transformTitle').get_by_text('Transform Hub',exact=False).wait_for(timeout=9000)
                assert citation in await page.locator('#transformBody').inner_text()
                if corporate_structure:
                    await page.get_by_text('Suggested follow-ups', exact=True).wait_for()
                    assert 'up to 3 provider request(s)' in await page.locator('#transformBody').inner_text()
                    assert await page.get_by_role('button', name='Open follow-up in Transform Hub').count() == 0
                saved=request(base,f'/api/projects/{pid}')
                assert saved['version']==2 and len(saved['nodes'])==2 and not saved['edges']
                if corporate_structure or sanctions_history:
                    assert await page.locator('#commitTransform').is_disabled()
                    await page.locator('#transformBody input[type=checkbox]').check()
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='3'",timeout=9000)
                await page.wait_for_function("document.querySelector('#syncState')?.textContent?.startsWith('Saved to database')",timeout=9000)
                result=request(base,f'/api/projects/{pid}')
                assert len(result['nodes'])==3 and len(result['edges'])==1
                assert result['edges'][0]['citation']==citation
                assert result['edges'][0]['confidence']=='Unverified'
                if corporate_structure or sanctions_history:
                    assert result['edges'][0]['label'] == finding['relation']
                    assert any(node['externalId'] == finding['externalId'] for node in result['nodes'])
                if corporate_structure:
                    target = next(node for node in result['nodes'] if node['externalId'] == finding['externalId'])
                    await page.get_by_role('button', name='Open follow-up in Transform Hub').click()
                    await page.get_by_text('Review the selected follow-up before running it.').wait_for()
                    assert await page.locator('#atlasHubNode').input_value() == target['id']
                    assert not await page.locator('#atlasHubRun').is_disabled()
                    assert request(base,f'/api/projects/{pid}') == result
                assert len(lookups) == 1 and not errors,errors
                await browser.close()
            print('PASS Transform Hub: catalog, typed selection, reviewed import, original citation, no automatic graph writes')
        finally:
            server.terminate()
            try:server.wait(timeout=5)
            except subprocess.TimeoutExpired:server.kill();server.wait()


if __name__=='__main__':
    asyncio.run(run())
    asyncio.run(run(corporate_structure=True))
    asyncio.run(run(sanctions_history=True))
