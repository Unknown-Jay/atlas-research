"""v0.25 Chromium smoke: paid-consent form, reviewed import, and console lookup.

Runs a local disposable Atlas API and intercepts ONLY external provider results.
No provider keys or actual paid requests are made.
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
TOKEN='atlas-optional-browser-disposable-token-123456789'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]


async def main():
    with tempfile.TemporaryDirectory() as d:
        port=free_port()
        env={**os.environ, 'DATABASE_URL':f'sqlite:///{d}/smoke.db',
             'ATLAS_API_TOKEN':TOKEN,'ATLAS_REQUIRE_TOKEN':'1',
             'ATLAS_HUNTER_API_KEY':'dummy-test-hunter',
             'ATLAS_TWILIO_API_KEY':'dummy-test-twilio',
             'ATLAS_TWILIO_API_SECRET':'dummy-test-secret',
             'ATLAS_VIRUSTOTAL_API_KEY':'dummy-test-vt',
             'ATLAS_URLSCAN_API_KEY':'dummy-test-urlscan',
             'ATLAS_ALLOW_BILLABLE_LOOKUPS':'1'}
        migration=subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,capture_output=True,text=True)
        assert migration.returncode == 0, migration.stderr
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1',
                                 '--port',str(port)],cwd=ROOT,env=env,
                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            base=f'http://127.0.0.1:{port}'
            for _ in range(70):
                try:
                    with urlopen(base+'/api/health',timeout=.4) as r:
                        if r.status==200:break
                except Exception:
                    await asyncio.sleep(.14)
            else:raise AssertionError('Atlas test server did not start')
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True, **chromium_launch_kwargs(),args=['--no-sandbox'])
                page=await browser.new_page(viewport={'width':1440,'height':900})
                errors=[]
                page.on('pageerror',lambda err:errors.append(str(err)))
                hunter={'provider':'Hunter','subject':'example.org','status':'found',
                        'metadata':{'paidLookup':True},'notice':'Public professional email lead; review before import.',
                        'findings':[{'type':'Email','label':'press@example.org',
                                     'relation':'provider-listed professional email (candidate)',
                                     'sourceUrl':'https://example.org/contact',
                                     'citation':'Hunter Domain Search example.org',
                                     'notes':'Candidate; no identity or current mailbox claim',
                                     'confidence':'Unverified'}]}
                urlscan={'provider':'urlscan.io','subject':'example.org','status':'found',
                         'notice':'Existing public scans only; no fresh scan submitted',
                         'metadata':{'scansReviewed':1},
                         'findings':[{'type':'Website','label':'https://example.org/',
                                      'relation':'archived public website observation',
                                      'sourceUrl':'https://urlscan.io/result/archived/',
                                      'citation':'urlscan.io public scan archive',
                                      'notes':'Archived public record only','confidence':'Unverified'}]}
                async def bridge_fetch(path,opts):
                    if path=='/api/transforms/optional-intelligence':
                        payload=json.loads(opts.get('body') or '{}')
                        if payload.get('provider')=='hunter' and not payload.get('allow_paid'):
                            return {'status':403,'payload':{'detail':'Explicit credit confirmation required'}}
                        return {'status':200,'payload':hunter if payload.get('provider')=='hunter' else urlscan}
                    def request():
                        body=opts.get('body')
                        req=Request(base+path,method=opts.get('method','GET'),
                                    data=body.encode() if body else None,headers=opts.get('headers') or {})
                        try:
                            with urlopen(req,timeout=10) as resp:
                                return {'status':resp.status,'payload':json.loads(resp.read())}
                        except HTTPError as ex:
                            return {'status':ex.code,'payload':json.loads(ex.read())}
                    return await asyncio.to_thread(request)
                await page.expose_function('bridgeFetch',bridge_fetch)
                bridge="""<script>window.fetch=async (path,opts={})=>{
                    const r=await window.bridgeFetch(path,opts);
                    return {status:r.status,ok:r.status<400,json:async()=>r.payload};};</script>"""
                page_html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge)
                await page.set_content(page_html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=10000)
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Intelligence Sources').click()
                await page.locator('#atlasSourceProvider').select_option('hunter')
                await page.locator('#atlasSourceValue').fill('example.org')
                assert await page.locator('#atlasSourcePaidRow').is_visible()
                assert not await page.locator('#atlasSourcePaid').is_checked()
                await page.locator('#atlasSourcePaid').check()
                await page.screenshot(path=str(screenshot_target('Atlas_v0_25_optional_sources_preview.png')),full_page=True)
                await page.locator('#atlasSourceForm button[type=submit]').click()
                await page.locator('.transformitem').first.wait_for(timeout=10000)
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'",timeout=10000)
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=10000)
                await page.set_content(page_html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='1'",timeout=10000)
                await page.locator('.atlas-menu-button').filter(has_text='Tools').click()
                await page.get_by_role('menuitem',name='Command center · Floating').click()
                await page.locator('#opsInput').fill('enrich urlscan example.org')
                await page.locator('#opsForm button[type=submit]').click()
                await page.locator('.transformitem').first.wait_for(timeout=10000)
                assert 'archived' in await page.locator('#transformBody').inner_text()
                assert not errors, errors
                await browser.close()
        finally:
            server.terminate()
            try:server.wait(timeout=4)
            except subprocess.TimeoutExpired:
                server.kill();server.wait()
    print('PASS: v0.25 consent form, approved graph import, persistence, console and no JavaScript errors')

if __name__=='__main__': asyncio.run(main())
