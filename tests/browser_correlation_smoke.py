"""v0.28.5 read-only correlation review smoke, using disposable authenticated SQLite.

Runs without public provider traffic; uses Playwright's managed Chromium on macOS.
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
TOKEN = 'atlas-correlation-test-browser-token-0123456789'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def request(base, path, method='GET', payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {'Authorization': 'Bearer ' + TOKEN, 'Accept': 'application/json'}
    if body is not None:
        headers['Content-Type'] = 'application/json'
    req = Request(base + path, data=body, headers=headers, method=method)
    with urlopen(req, timeout=10) as response:
        return json.loads(response.read())


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        port = free_port()
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{tmp}/correlation.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_MONITORING_ENABLED': '0'}
        migration = subprocess.run([sys.executable,'-m','alembic','upgrade','head'],
                                   cwd=ROOT,env=env,text=True,capture_output=True)
        assert migration.returncode == 0, migration.stderr
        server = subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app',
                                   '--host','127.0.0.1','--port',str(port)],
                                  cwd=ROOT,env=env,stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(100):
                try:
                    with urlopen(base+'/api/health',timeout=.35) as response:
                        if response.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.12)
            else:
                raise AssertionError('Atlas test server did not start')
            created = request(base,'/api/projects','POST',{'title':'Correlation smoke case'})
            pid = created['id']
            saved = request(base,f'/api/projects/{pid}','PUT', {
                'title':'Correlation smoke case','version':created['version'],
                'nodes':[{'id':'actor','type':'Organization','label':'Actor A','x':-100,'y':20},
                         {'id':'asset','type':'Organization','label':'Asset B','x':100,'y':20}],
                'edges':[{'id':'edge-1','source':'actor','target':'asset','label':'controls',
                          'confidence':'Unverified','citation':'Publisher A',
                          'url':'https://one.example/item'},
                         {'id':'edge-2','source':'actor','target':'asset','label':'does not control',
                          'confidence':'Unverified','citation':'Publisher B',
                          'url':'https://two.example/item'}], 'history':[]})
            assert saved['version'] == created['version'] + 1
            before = request(base,f'/api/projects/{pid}')
            async with async_playwright() as playwright:
                chromium = os.environ.get('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                options = {'executable_path':chromium} if chromium else {}
                browser = await playwright.chromium.launch(headless=True, args=['--no-sandbox'],**options)
                try:
                    page = await browser.new_page(viewport={'width':1440,'height':900})
                    page.set_default_timeout(9000)
                    errors=[]
                    page.on('pageerror', lambda err:errors.append(str(err)))
                    async def bridge(path, opts):
                        def sync():
                            headers = opts.get('headers') or {}
                            payload = (opts.get('body') or '').encode() or None
                            req = Request(base+path, method=opts.get('method','GET'),
                                          headers=headers,data=payload)
                            try:
                                with urlopen(req,timeout=10) as r:
                                    return {'status':r.status,'payload':json.loads(r.read())}
                            except HTTPError as err:
                                return {'status':err.code,'payload':json.loads(err.read())}
                        return await asyncio.to_thread(sync)
                    await page.expose_function('bridgeFetch',bridge)
                    script = """<script>window.fetch=async(path,opts={})=>{const r=await window.bridgeFetch(path,opts);return {ok:r.status<400,status:r.status,json:async()=>r.payload};};</script>"""
                    html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+script)
                    await page.set_content(html,wait_until='load')
                    await page.locator('#atlasTokenField').fill(TOKEN)
                    await page.locator('#atlasConnect').click()
                    await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=14000)
                    assert await page.locator('#edgeCount').inner_text() == '2'
                    await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                    await page.get_by_role('menuitem', name='Advanced Investigation').click()
                    await page.locator('[data-advtab="correlations"]').click()
                    await page.wait_for_function("document.querySelector('#advStatus').textContent.includes('review groups')",timeout=14000)
                    text=await page.locator('#advBody').inner_text()
                    assert 'Actor A → control → Asset B' in text, text
                    assert 'explicit claim tension' in text
                    assert 'multiple publisher domains' in text
                    await page.locator('.atlas-adv-evidence summary').first.click()
                    assert await page.locator('.atlas-adv-evidence-item').count()==2
                    await page.locator('.atlas-adv-filter').select_option('reused_reference')
                    assert 'No saved relationship groups' in await page.locator('#advBody').inner_text()
                    await page.locator('.atlas-adv-filter').select_option('explicit_claim_tension')
                    await page.locator('.atlas-adv-evidence summary').first.click()
                    await page.locator('.atlas-adv-evidence-item button').first.click()
                    assert await page.locator('.atlas-adv-backdrop').is_hidden()
                    assert request(base,f'/api/projects/{pid}')==before
                    assert not errors,errors
                finally:
                    await browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill();server.wait(timeout=5)
    print('PASS: v0.28.5 correlation tab, source inspection, filter and unchanged graph')


if __name__=='__main__':
    asyncio.run(main())
