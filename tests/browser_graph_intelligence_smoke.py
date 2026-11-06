"""Optional browser smoke test, real local Atlas API + SQLite, no external services.

Usage: python tests/browser_graph_intelligence_smoke.py
Requires Chromium and Playwright Python. Set ATLAS_INTEL_SCREENSHOT to choose output.
The default browser path is /usr/bin/chromium; change it on macOS.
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
from browser_runtime import chromium_launch_kwargs, screenshot_target

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.version import VERSION
TOKEN='atlas-intelligence-browser-smoke-test-token-very-long'
SCREENSHOT=Path(os.environ.get('ATLAS_INTEL_SCREENSHOT',str(Path(tempfile.gettempdir())/'atlas_v015_network_intelligence_preview.png')))


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]


def request(url,method='GET',payload=None,token=True):
    headers={'Accept':'application/json'}
    if token: headers['Authorization']='Bearer '+TOKEN
    if payload is not None:headers['Content-Type']='application/json'
    req=Request(url,method=method,headers=headers,
                data=json.dumps(payload).encode('utf-8') if payload is not None else None)
    with urlopen(req,timeout=10) as resp:return json.loads(resp.read())


async def run():
    with tempfile.TemporaryDirectory() as folder:
        port=free_port();base=f'http://127.0.0.1:{port}'
        env={**os.environ,'DATABASE_URL':f'sqlite:///{folder}/intel-smoke.db',
             'ATLAS_API_TOKEN':TOKEN,'ATLAS_REQUIRE_TOKEN':'1'}
        migration=subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,capture_output=True,text=True)
        assert migration.returncode==0,migration.stderr
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1',
             '--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(70):
                try:
                    with urlopen(base+'/api/health',timeout=.4):break
                except Exception: await asyncio.sleep(.14)
            else:raise AssertionError('Server did not start')
            try:request(base+'/api/projects',token=False);raise AssertionError('Missing authentication not blocked')
            except HTTPError as exc:assert exc.code==401
            project=request(base+'/api/projects',method='POST',payload={'title':'Intelligence Demo'})
            pid=project['id']
            graph={'version':1,'title':'Intelligence Demo','nodes':[
                {'id':'a','type':'Organization','label':'Acme Research','x':-180,'y':-100},
                {'id':'b','type':'Organization','label':'Boreal Research','x':160,'y':-90},
                {'id':'ip','type':'IP Address','label':'192.0.2.7','x':0,'y':-20},
                {'id':'domain','type':'Domain','label':'example.org','x':0,'y':130},
                {'id':'c','type':'Organization','label':'Comet Research','x':-180,'y':150},
                {'id':'alone','type':'Person','label':'Unknown Subject','x':230,'y':180},
            ],'edges':[
                {'id':'e1','source':'a','target':'ip','label':'observed via','confidence':'Documented','url':'https://example.org/a','citation':'DNS observation A'},
                {'id':'e2','source':'b','target':'ip','label':'observed via','confidence':'Documented','url':'https://example.org/b','citation':'DNS observation B'},
                {'id':'e3','source':'a','target':'domain','label':'documented association','confidence':'Documented','url':'https://example.org/c','citation':'Registry record'},
                {'id':'e4','source':'b','target':'domain','label':'possible association','confidence':'Unverified'},
                {'id':'e5','source':'c','target':'ip','label':'possible association','confidence':'Probable'}]}
            saved=request(base+'/api/projects/'+pid,method='PUT',payload=graph)
            assert saved['version']==2
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True,**chromium_launch_kwargs(),args=['--no-sandbox','--disable-dev-shm-usage'])
                page=await browser.new_page(viewport={'width':1536,'height':900},device_scale_factor=1)
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                # Chromium is not permitted to navigate to local HTTP in this runner.
                # Use the actual HTML/JS with a fetch bridge to the live FastAPI server.
                async def bridge_fetch(path,opts):
                    def req():
                        data=opts.get('body')
                        message=Request(base+path,method=opts.get('method','GET'),
                          data=data.encode('utf-8') if data else None,headers=opts.get('headers') or {})
                        try:
                            with urlopen(message,timeout=10) as response:
                                return {'status':response.status,'payload':json.loads(response.read())}
                        except HTTPError as exc:
                            return {'status':exc.code,'payload':json.loads(exc.read())}
                    return await asyncio.to_thread(req)
                await page.expose_function('bridgeFetch',bridge_fetch)
                bridge="""<script>
                window.fetch=async (path,opts={})=>{
                  const response=await window.bridgeFetch(path,opts);
                  return {status:response.status,ok:response.status<400,json:async()=>response.payload};
                };
                </script>"""
                page_html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge)
                await page.set_content(page_html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#nodeCount')?.textContent==='6'",timeout=9000)
                assert ('V'+VERSION) in (await page.locator('.brandsub').inner_text()).upper()
                await page.locator('.atlas-intel-trigger').click()
                await page.locator('#atlasIntelTitle').wait_for()
                assert '6' in await page.locator('.atlas-intel-grid').inner_text()
                await page.locator('.atlas-intel-tab').filter(has_text='Research leads').click()
                await page.get_by_text('Acme Research ↔ Boreal Research').wait_for(timeout=7000)
                await page.locator('.atlas-intel-evidence summary').first.click()
                assert 'DNS observation' in await page.locator('.atlas-intel-evidence').first.inner_text()
                await page.locator('.atlas-intel-tab').filter(has_text='Shortest path').click()
                await page.locator('#intelPathFrom').select_option('a')
                await page.locator('#intelPathTo').select_option('b')
                await page.get_by_role('button',name='Find paths').click()
                await page.get_by_text('2 hop(s):').wait_for(timeout=7000)
                # Two loop-free routes exist: via IP and via domain.
                await page.wait_for_function("document.querySelectorAll('#intelPathResults .atlas-intel-path-result').length===2",timeout=7000)
                assert 'Alternative 2' in await page.locator('#intelPathResults').inner_text()
                await page.locator('#intelSourced').check()
                await page.get_by_role('button',name='Find paths').click()
                await page.wait_for_function("document.querySelectorAll('#intelPathResults .atlas-intel-path-result').length===1",timeout=7000)
                await page.locator('#intelDocumented').check()
                assert not await page.locator('#intelSourced').is_checked()
                await page.get_by_role('button',name='Find paths').click()
                await page.get_by_text('2 hop(s):').wait_for(timeout=7000)
                await page.locator('#intelPathDirection').select_option('forward')
                await page.get_by_role('button',name='Find paths').click()
                await page.locator('#intelPathResults').get_by_text('No path found',exact=False).wait_for(timeout=7000)
                await page.locator('#intelPathDirection').select_option('undirected')
                await page.locator('#intelDocumented').uncheck()
                await page.locator('#intelPathAvoid').select_option('ip')
                await page.get_by_role('button',name='Find paths').click()
                await page.locator('#intelPathResults').get_by_text('example.org',exact=False).first.wait_for(timeout=7000)
                assert await page.locator('#intelPathResults .atlas-intel-path-result').count()==1
                await page.locator('.atlas-intel-tab').filter(has_text='Shared neighbors').click()
                await page.locator('#intelSharedEntity').select_option('a')
                await page.get_by_role('button',name='Find overlaps').click()
                await page.locator('#intelSharedResults').get_by_text('Boreal Research · Organization').wait_for(timeout=7000)
                await page.locator('.atlas-intel-tab').filter(has_text='Clusters').click()
                await page.locator('.atlas-intel-button').filter(has_text='Highlight').first.click()
                assert await page.locator('.atlas-intel-backdrop').is_hidden()
                assert '0 selected' not in await page.locator('.atlas-group-count').inner_text()
                await page.locator('.atlas-menu-button').filter(has_text='Tools').click()
                await page.get_by_role('menuitem',name='Command center · Floating').click()
                await page.locator('#opsInput').fill('intel candidates')
                await page.locator('#opsForm button[type=submit]').click()
                await page.get_by_text('Graph intelligence opened. Findings are read-only').wait_for(timeout=8000)
                await page.locator('.atlas-intel-tab').filter(has_text='Overview').click()
                await page.screenshot(path=str(SCREENSHOT),full_page=True)
                assert not errors,errors
                await browser.close()
            after=request(base+'/api/projects/'+pid)
            assert after['version']==2 and len(after['edges'])==5
            print('PASS Graph Intelligence: research leads, paths, shared neighbors, clusters, console, auth, no writes')
            print('SCREENSHOT',SCREENSHOT)
        finally:
            server.terminate()
            try:server.wait(timeout=5)
            except subprocess.TimeoutExpired:server.kill();server.wait()


if __name__=='__main__':asyncio.run(run())
