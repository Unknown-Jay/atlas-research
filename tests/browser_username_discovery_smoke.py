"""v0.28.1.1 Chromium smoke: public discovery + public channel + explicit approval.

Uses disposable local SQLite, real Atlas authentication and project API, and
one intercepted discovery response. No external provider queries or keys.
Run: python3 tests/browser_username_discovery_smoke.py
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

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'atlas-username-browser-test-token-at-least-32'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        port = free_port()
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{tmp}/discovery.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_MONITORING_ENABLED': '0'}
        migration = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                   cwd=ROOT, env=env, capture_output=True, text=True)
        assert migration.returncode == 0, migration.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(port)],
                                  cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(90):
                try:
                    with urlopen(base+'/api/health', timeout=.4) as r:
                        if r.status == 200: break
                except Exception:
                    await asyncio.sleep(.15)
            else:
                raise AssertionError('Atlas disposable backend did not start')
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(**chromium_launch_kwargs(), headless=True,

                                                     args=['--no-sandbox'])
                page = await browser.new_page(viewport={'width': 1450, 'height': 900})
                errors=[]
                page.on('pageerror', lambda exc: errors.append(str(exc)))
                response = {
                    'provider':'Atlas Public Username Discovery','subject':'ExampleUser',
                    'status':'found',
                    'notice':'Matching handles do not establish real-world identity.',
                    'findings':[{'type':'Website','label':'https://github.com/ExampleUser',
                                 'relation':'candidate public github account',
                                 'citation':'GitHub public user API','externalId':'github:101',
                                 'sourceUrl':'https://github.com/ExampleUser',
                                 'notes':'Platform account exists; identity unverified.',
                                 'confidence':'Unverified'},
                                {'type':'Website','label':'https://t.me/ExampleUser',
                                 'relation':'candidate public telegram channel',
                                 'citation':'Telegram public web channel preview',
                                 'externalId':'telegram-public-channel:exampleuser',
                                 'sourceUrl':'https://t.me/s/ExampleUser',
                                 'notes':'Public channel exists; identity unverified.',
                                 'confidence':'Unverified'}],
                    'metadata':{'identityVerified':False,'providerChecks':[
                        {'provider':'github','status':'found'},
                        {'provider':'gitlab','status':'not_found'},
                        {'provider':'bluesky','status':'unavailable'},
                        {'provider':'telegram_public_web','status':'found'}],
                        'unverifiedLinks':[
                          {'platform':'Instagram','url':'https://www.instagram.com/ExampleUser/',
                           'status':'not_checked','importable':False},
                          {'platform':'X','url':'https://x.com/ExampleUser',
                           'status':'not_checked','importable':False},
                          {'platform':'Telegram','url':'https://t.me/ExampleUser',
                           'status':'found','importable':False}]}}
                async def bridge_fetch(path, options):
                    if path == '/api/transforms/username-discovery':
                        body = json.loads(options.get('body') or '{}')
                        assert body['username'] == 'ExampleUser'
                        return {'status':200,'payload':response}
                    def transport():
                        body = options.get('body')
                        request = Request(base+path, method=options.get('method','GET'),
                            data=body.encode('utf-8') if body else None,
                            headers=options.get('headers') or {})
                        try:
                            with urlopen(request,timeout=12) as r:
                                return {'status':r.status,'payload':json.loads(r.read())}
                        except HTTPError as exc:
                            return {'status':exc.code,'payload':json.loads(exc.read())}
                    return await asyncio.to_thread(transport)
                await page.expose_function('bridgeFetch', bridge_fetch)
                bridge = '''<script>window.fetch=async (path,opts={})=>{
                    const r=await window.bridgeFetch(path,opts);
                    return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>'''
                page_html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge)
                await page.set_content(page_html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=10000)
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Public Username Discovery').click()
                await page.locator('#atlasDiscoveryHandle').fill('ExampleUser')
                print('step: submit',flush=True)
                await page.locator('#atlasDiscoveryForm button[type=submit]').click()
                print('step: await result',flush=True)
                await page.locator('.transformitem').first.wait_for(timeout=10000)
                assert await page.locator('.transformitem').count()==2
                assert await page.locator('.atlas-discovery-link-list a').count()==3
                assert 'public channel preview found' in (await page.locator('.atlas-discovery-links').inner_text())
                assert 'unchecked' in (await page.locator('.atlas-discovery-links').inner_text()).lower()
                assert await page.locator('#edgeCount').inner_text() == '0'
                assert 'github: found' in (await page.locator('#transformBody').inner_text())
                print('step: click approve',flush=True)
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='2'",timeout=10000)
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=10000)
                # Confirm the candidate link was NOT automatically added as an evidence-backed entity.
                def read_saved():
                    headers={'Authorization':'Bearer '+TOKEN}
                    with urlopen(Request(base+'/api/projects', headers=headers), timeout=8) as r:
                        ids=json.loads(r.read())
                    assert ids, 'No project returned'
                    with urlopen(Request(base+'/api/projects/'+ids[0]['id'],headers=headers),timeout=8) as r:
                        return json.loads(r.read())
                print('step: get persisted',flush=True)
                saved = await asyncio.to_thread(read_saved)
                records = {'nodes':saved['nodes'],'edges':saved['edges']}
                assert len(records['nodes'])==3,records
                assert all(edge['confidence']=='Unverified' for edge in records['edges']),records
                assert all('instagram' not in n['label'].lower() for n in records['nodes'])
                assert not errors, errors
                print('step: close browser',flush=True)
                await browser.close()
        finally:
            server.terminate()
            try:server.wait(timeout=4)
            except subprocess.TimeoutExpired:server.kill();server.wait()
    print('PASS: v0.28.1.1 active public channel evidence, unchecked links, reviewed import and no JS errors')


if __name__ == '__main__':
    asyncio.run(main())
