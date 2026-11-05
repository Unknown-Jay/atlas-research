"""v0.29.1 AI-ready deterministic analysis browser smoke; no provider access.

Uses a disposable authenticated SQLite investigation and headless Chromium.
"""
import asyncio
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'atlas-analysis-browser-test-token-1234567890'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(base, path, method='GET', payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {'Authorization': 'Bearer ' + TOKEN, 'Accept':'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = Request(base + path, method=method, headers=headers, data=data)
    with urlopen(req,timeout=10) as resp:
        return json.loads(resp.read())


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        port = free_port()
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{tmp}/analysis.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN':'1',
               'ATLAS_AI_PROVIDER':'off', 'OPENAI_API_KEY':'',
               'ATLAS_MONITORING_ENABLED':'0'}
        migration = subprocess.run([sys.executable,'-m','alembic','upgrade','head'],
                                   cwd=ROOT,env=env,capture_output=True,text=True,timeout=30)
        assert migration.returncode == 0, migration.stderr
        server = subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app',
                                   '--host','127.0.0.1','--port',str(port)],
                                  cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(100):
                try:
                    with urlopen(base+'/api/health',timeout=.4) as response:
                        if response.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Atlas test server failed to start')
            created = request(base,'/api/projects','POST',{'title':'Analysis browser smoke'})
            pid = created['id']
            saved = request(base,f'/api/projects/{pid}','PUT',{
                'title':'Analysis browser smoke','version':created['version'],
                'nodes':[{'id':id,'type':'Organization','label':name,'x':x,'y':y}
                         for id,name,x,y in [('a','Alpha Org',-160,0),('b','Beta Org',0,0),('c','Gamma Org',160,0)]],
                'edges':[{'id':'e1','source':'a','target':'b','label':'controls',
                          'citation':'Source A','url':'https://first.example/document'},
                         {'id':'e2','source':'a','target':'b','label':'does not control',
                          'citation':'Source B','url':'https://second.example/document'},
                         {'id':'e3','source':'b','target':'c','label':'connected to'}],
                'history': []})
            assert saved['version'] == created['version'] + 1
            before = request(base,f'/api/projects/{pid}')
            async with async_playwright() as playwright:
                chromium = os.environ.get('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                opts = {'executable_path':chromium} if chromium else {}
                browser = await playwright.chromium.launch(headless=True,args=['--no-sandbox'],**opts)
                try:
                    page = await browser.new_page(viewport={'width':1440,'height':900})
                    page.set_default_timeout(10000)
                    errors=[]; called=[]
                    page.on('pageerror', lambda err: errors.append(str(err)))
                    async def bridge(path,options):
                        called.append(str(path))
                        def sync():
                            body = (options.get('body') or '').encode() or None
                            req = Request(base+path,method=options.get('method','GET'),
                                          headers=options.get('headers') or {},data=body)
                            try:
                                with urlopen(req,timeout=10) as r:
                                    return {'status':r.status,'payload':json.loads(r.read())}
                            except HTTPError as exc:
                                return {'status':exc.code,'payload':json.loads(exc.read())}
                        return await asyncio.to_thread(sync)
                    await page.expose_function('bridgeFetch',bridge)
                    script = """<script>window.fetch=async(path,opts={})=>{const r=await window.bridgeFetch(path,opts);return {ok:r.status<400,status:r.status,json:async()=>r.payload};};</script>"""
                    html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+script)
                    await page.set_content(html,wait_until='load')
                    await page.locator('#atlasTokenField').fill(TOKEN)
                    await page.locator('#atlasConnect').click()
                    await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=15000)
                    assert await page.locator('#edgeCount').inner_text() == '3'
                    await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                    await page.get_by_role('menuitem', name='Advanced Investigation').click()
                    await page.locator('[data-advtab="analysis"]').click()
                    await page.wait_for_function("document.querySelector('#advStatus').textContent.includes('Local analysis ready')",timeout=15000)
                    body = await page.locator('#advBody').inner_text()
                    assert 'Deterministic · no model invoked' in body, body
                    assert 'SAVED INVESTIGATION OVERVIEW' in body
                    assert 'EVIDENCE-LINKED OBSERVATIONS' in body
                    assert 'SUGGESTED RESEARCH QUESTIONS' in body
                    assert 'Alpha Org' in body
                    assert 'opposing directional assertions' in body
                    assert await page.locator('.atlas-adv-evidence summary').count() >= 1
                    await page.locator('.atlas-adv-evidence summary').first.click()
                    assert '[R1]' in await page.locator('.atlas-adv-evidence-item').first.inner_text()
                    await page.locator('.atlas-adv-evidence-item button').first.click()
                    assert await page.locator('.atlas-adv-backdrop').is_hidden()
                    assert request(base,f'/api/projects/{pid}') == before
                    assert any('/analysis-workspace' in path for path in called)
                    assert not any('/assistant' in path for path in called),called
                    assert not errors,errors
                finally:
                    await browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill();server.wait(timeout=5)
    print('PASS: v0.29.1 deterministic analysis, source refs, no model calls and unchanged graph')


if __name__ == '__main__':
    asyncio.run(main())
