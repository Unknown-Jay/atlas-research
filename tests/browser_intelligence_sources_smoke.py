"""Chromium integration test using a real Atlas FastAPI/SQLite backend, simulated public providers.
Run: python tests/browser_intelligence_sources_smoke.py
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

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'atlas-intelligence-browser-token-at-least-32-chars'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


async def main():
    with tempfile.TemporaryDirectory() as directory:
        port = free_port()
        env = {**os.environ, 'DATABASE_URL': f'sqlite:///{directory}/intel-test.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1'}
        migration = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                   cwd=ROOT, env=env, capture_output=True, text=True)
        assert migration.returncode == 0, migration.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1',
                                   '--port', str(port)], cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{port}'
            for _ in range(90):
                try:
                    with urlopen(base+'/api/health',timeout=.4) as response:
                        if response.status == 200: break
                except Exception:
                    await asyncio.sleep(.14)
            else:
                raise AssertionError('Atlas server startup failed')
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True, **chromium_launch_kwargs(),args=['--no-sandbox'])
                page = await browser.new_page(viewport={'width':1440,'height':900})
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                gleif = {'provider':'GLEIF Legal Entity Records','subject':'Example Holdings Oy','status':'found',
                         'metadata':{},'notice':'Candidate registry match; analyst review required.',
                         'findings':[{'type':'Organization','label':'Example Holdings Oy',
                                      'relation':'candidate LEI record',
                                      'sourceUrl':'https://api.gleif.org/api/v1/lei-records/529900T8BM49AURSDO55',
                                      'citation':'GLEIF LEI Golden Copy · 529900T8BM49AURSDO55',
                                      'notes':'Candidate record; compare jurisdiction and legal identifier.',
                                      'externalId':'lei:529900T8BM49AURSDO55','confidence':'Unverified'}]}
                bluesky = {'provider':'Bluesky Public Profile','subject':'example.bsky.social','status':'found',
                           'metadata':{'handle':'example.bsky.social','did':'did:plc:'+'a'*24,'identityVerified':False},
                           'notice':'Handle does not prove a human identity.',
                           'findings':[{'type':'Website','label':'https://bsky.app/profile/did:plc:'+'a'*24,
                                        'relation':'public Bluesky profile',
                                        'sourceUrl':'https://bsky.app/profile/did:plc:'+'a'*24,
                                        'citation':'Bluesky AppView exact account','notes':'Public account',
                                        'externalId':'bluesky:did:plc:'+'a'*24,'confidence':'Unverified'}]}
                async def bridge_fetch(path,opts):
                    if path=='/api/transforms/intelligence':
                        payload=json.loads(opts.get('body') or '{}')
                        return {'status':200,'payload':gleif if payload.get('provider')=='gleif' else bluesky}
                    def request():
                        body=opts.get('body')
                        req=Request(base+path,method=opts.get('method','GET'),
                                    data=body.encode('utf-8') if body else None,headers=opts.get('headers') or {})
                        try:
                            with urlopen(req, timeout=10) as response:
                                return {'status':response.status,'payload':json.loads(response.read())}
                        except HTTPError as exc:
                            return {'status':exc.code,'payload':json.loads(exc.read())}
                    return await asyncio.to_thread(request)
                await page.expose_function('bridgeFetch',bridge_fetch)
                bridge="""<script>window.fetch=async (path,opts={})=>{
                  const r=await window.bridgeFetch(path,opts);
                  return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>"""
                page_html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge)
                await page.set_content(page_html, wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')", timeout=9000)
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Intelligence Sources').click()
                await page.locator('#atlasSourceProvider').select_option('gleif')
                await page.locator('#atlasSourceValue').fill('Example Holdings Oy')
                await page.screenshot(path=str(screenshot_target('Atlas_v0_24_source_dialog_preview.png')), full_page=True)
                await page.locator('#atlasSourceForm button[type=submit]').click()
                await page.locator('.transformitem').first.wait_for(timeout=9000)
                assert await page.locator('.transformitem').count()==1
                await page.screenshot(path=str(screenshot_target('Atlas_v0_24_review_preview.png')), full_page=True)
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'", timeout=9000)
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')", timeout=9000)
                assert await page.locator('#nodeCount').inner_text()=='2'
                await page.set_content(page_html, wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'", timeout=9000)
                assert 'Example Holdings Oy' in await page.locator('#entityList').inner_text()
                await page.locator('.atlas-menu-button').filter(has_text='Tools').click()
                await page.get_by_role('menuitem',name='Command center · Floating').click()
                await page.locator('#opsInput').fill('enrich bluesky example.bsky.social')
                await page.locator('#opsForm button[type=submit]').click()
                await page.locator('#opsOutput').get_by_text('Review public-source findings before import').wait_for(timeout=9000)
                await page.locator('.transformitem').first.wait_for()
                await page.screenshot(path=str(screenshot_target('Atlas_v0_24_intelligence_sources_preview.png')),full_page=True)
                assert not errors, errors
                await browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill();server.wait()
    print('PASS: Intelligence Sources dialog, reviewed graph import, persistence, command center, no JS exceptions')

if __name__=='__main__':
    asyncio.run(main())
