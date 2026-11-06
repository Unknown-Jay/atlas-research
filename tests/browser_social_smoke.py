"""Optional Chromium smoke test. Live Atlas API, simulated third-party profile response.
Run: python tests/browser_social_smoke.py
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
TOKEN='atlas-social-browser-test-token-at-least-32-chars'

def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]

async def main():
    with tempfile.TemporaryDirectory() as d:
        port=free_port()
        env={**os.environ,'DATABASE_URL':f'sqlite:///{d}/social-test.db',
             'ATLAS_API_TOKEN':TOKEN,'ATLAS_REQUIRE_TOKEN':'1'}
        m=subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,capture_output=True,text=True)
        assert m.returncode==0,m.stderr
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1',
                                 '--port',str(port)],cwd=ROOT,env=env,
                                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            base=f'http://127.0.0.1:{port}'
            for _ in range(90):
                try:
                    with urlopen(base+'/api/health',timeout=.4) as r:
                        if r.status==200:break
                except Exception: await asyncio.sleep(.15)
            else:raise AssertionError('Atlas server did not start')
            async with async_playwright() as playwright:
                browser=await playwright.chromium.launch(headless=True, **chromium_launch_kwargs(),args=['--no-sandbox'])
                page=await browser.new_page(viewport={'width':1460,'height':900})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                payload={'provider':'GitHub Social Intelligence','subject':'SampleCoder', 'status':'found',
                  'metadata':{'platform':'github','username':'SampleCoder','publicDisplayName':'Sample Researcher',
                              'publicBio':'Fictional demo profile','accountId':'12345','identityVerified':False},
                  'notice':'Exact public handle; not proof of shared identity.',
                  'findings':[{'type':'Website','label':'https://github.com/SampleCoder',
                               'relation':'public GitHub profile','sourceUrl':'https://github.com/SampleCoder',
                               'citation':'GitHub public API exact username SampleCoder',
                               'notes':'Identity not established','externalId':'github:12345'}]}
                async def bridge_fetch(path,opts):
                    if path=='/api/transforms/social/username':
                        return {'status':200,'payload':payload}
                    def req():
                        body=opts.get('body')
                        request=Request(base+path,method=opts.get('method','GET'),
                            data=body.encode('utf-8') if body else None,headers=opts.get('headers') or {})
                        try:
                            with urlopen(request,timeout=10) as response:
                                return {'status':response.status,'payload':json.loads(response.read())}
                        except HTTPError as exc:
                            return {'status':exc.code,'payload':json.loads(exc.read())}
                    return await asyncio.to_thread(req)
                await page.expose_function('bridgeFetch',bridge_fetch)
                bridge="""<script>
                window.fetch=async (path,opts={})=>{
                    const r=await window.bridgeFetch(path,opts);
                    return {status:r.status,ok:r.status<400,json:async()=>r.payload};
                };
                </script>"""
                page_html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge)
                await page.set_content(page_html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=8000)
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Social Intelligence').click()
                await page.locator('#atlasSocialPlatform').select_option('github')
                await page.locator('#atlasSocialUsername').fill('SampleCoder')
                await page.locator('#atlasSocialForm button[type=submit]').click()
                await page.locator('.transformitem').first.wait_for(timeout=8000)
                assert await page.locator('.transformitem').count()==1
                assert 'Identity verified: NO' in await page.locator('#transformBody').inner_text()
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'",timeout=8000)
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=8000)
                assert await page.locator('#nodeCount').inner_text()=='2'
                await page.set_content(page_html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'",timeout=8000)
                assert 'https://github.com/SampleCoder' in await page.locator('#entityList').inner_text()
                # Native console invokes the same review system.
                await page.locator('.atlas-menu-button').filter(has_text='Tools').click()
                await page.get_by_role('menuitem',name='Command center · Floating').click()
                await page.locator('#opsInput').fill('social github SampleCoder')
                await page.locator('#opsForm button[type=submit]').click()
                await page.locator('#opsOutput').get_by_text('Review public profile before import').wait_for(timeout=8000)
                await page.locator('#cancelTransform').click()
                await page.locator('.atlas-console-icon[data-mode="close"]').click()
                await page.screenshot(path=str(screenshot_target('atlas_social_v014_preview.png')),full_page=True)
                assert not errors, errors
                await browser.close()
        finally:
            server.terminate()
            try:server.wait(timeout=4)
            except subprocess.TimeoutExpired:server.kill();server.wait()
    print('PASS: Social lookup, review, graph import, persistence, console; no JS errors')

if __name__=='__main__':asyncio.run(main())
