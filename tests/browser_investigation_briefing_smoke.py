"""v0.29.0 read-only investigation briefing smoke, using disposable authenticated SQLite.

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
TOKEN = 'atlas-briefing-test-browser-token-0123456789'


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
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{tmp}/briefing.db',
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
            created = request(base,'/api/projects','POST',{'title':'Briefing smoke case'})
            pid = created['id']
            saved = request(base,f'/api/projects/{pid}','PUT', {
                'title':'Briefing smoke case','version':created['version'],
                'nodes':[{'id':'hub-a','type':'Organization','label':'Hub A','x':-120,'y':20},
                         {'id':'bridge','type':'Organization','label':'Bridge Entity','x':0,'y':20},
                         {'id':'hub-b','type':'Event','label':'Event B','x':120,'y':20},
                         {'id':'leaf-a','type':'Document','label':'Leaf A','x':-150,'y':90},
                         {'id':'leaf-b','type':'Document','label':'Leaf B','x':150,'y':90}],
                'edges':[{'id':'e1','source':'hub-a','target':'bridge','label':'connected to'},
                         {'id':'e2','source':'bridge','target':'hub-b','label':'connected to'},
                         {'id':'e3','source':'hub-a','target':'leaf-a','label':'controls',
                          'citation':'Publisher A', 'url':'https://one.example/story'},
                         {'id':'e4','source':'hub-a','target':'leaf-a','label':'does not control',
                          'citation':'Publisher B', 'url':'https://two.example/story'},
                         {'id':'e5','source':'hub-b','target':'leaf-b','label':'observed'}],
                'history':[]})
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
                    assert await page.locator('#edgeCount').inner_text() == '5'
                    await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                    await page.get_by_role('menuitem', name='Advanced Investigation').click()
                    await page.locator('[data-advtab="briefing"]').click()
                    await page.wait_for_function("document.querySelector('#advStatus').textContent.includes('Briefing from')",timeout=14000)
                    text=await page.locator('#advBody').inner_text()
                    assert 'INVESTIGATION COVERAGE' in text, text
                    assert 'CENTRAL NETWORK ANCHORS' in text
                    assert 'CONNECTING POINTS' in text
                    assert 'Bridge Entity' in text
                    assert 'RESEARCH GAPS AND NEXT CHECKS' in text
                    assert 'Review opposing saved claims' in text
                    assert 'Find original relationship evidence' in text
                    assert await page.locator('.atlas-adv-brief-stat').count()==6
                    await page.locator('.atlas-adv-evidence summary').first.click()
                    assert await page.locator('.atlas-adv-evidence-item').count() >= 1
                    # Selecting evidence changes only UI focus, not the saved investigation.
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
    print('PASS: v0.29.0 briefing, source links, structural bridge, gaps and unchanged graph')


if __name__=='__main__':
    asyncio.run(main())
