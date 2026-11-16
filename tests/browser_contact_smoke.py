"""Optional Chromium test for Atlas v0.13; mocks only external provider findings."""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from playwright.async_api import async_playwright
from browser_runtime import chromium_launch_kwargs, screenshot_target

ROOT=Path(__file__).resolve().parents[1]
TOKEN='atlas-contact-browser-token-very-secret-1234'

def port_free():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));return sock.getsockname()[1]

async def main():
    with tempfile.TemporaryDirectory() as temp:
        port=port_free()
        env={**os.environ,'DATABASE_URL':'sqlite:///'+str(Path(temp)/'atlas.db'),
             'ATLAS_API_TOKEN':TOKEN,'ATLAS_REQUIRE_TOKEN':'1'}
        migrate=subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=ROOT,env=env,capture_output=True,text=True)
        assert migrate.returncode==0,migrate.stderr
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        base=f'http://127.0.0.1:{port}'
        try:
            for _ in range(90):
                try:
                    with urlopen(base+'/api/health',timeout=.3) as res:
                        if res.status==200:break
                except Exception:await asyncio.sleep(.1)
            else:raise AssertionError('Could not start API')
            async with async_playwright() as p:
                browser=await p.chromium.launch(headless=True,**chromium_launch_kwargs(),args=['--no-sandbox'])
                page=await browser.new_page(viewport={'width':1460,'height':940},device_scale_factor=1)
                errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
                async def bridge_fetch(path,opts):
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
                bridge_state=[bridge_fetch]
                async def delegate(path,opts):return await bridge_state[0](path,opts)
                await page.expose_function('bridgeFetch',delegate)
                bridge='<script>\n                window.fetch=async (path,opts={})=>{\n                    const r=await window.bridgeFetch(path,opts);\n                    return {status:r.status,ok:r.status<400,json:async()=>r.payload};\n                };\n                </script>'
                page_html=(ROOT/'app/static/index.html').read_text().replace('<head>','<head>'+bridge)
                await page.set_content(page_html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')")
                async def mock_email(path,opts):
                    if path=='/api/transforms/contact/email':
                        return {'status':200,'payload':{
                        'provider':'Email Intelligence','metadata':{'domain':'example.org','mxStatus':'records_found','mxHosts':['mail.example.org'],'mailboxVerified':False},
                        'notice':'Public DNS only; no mailbox check.',
                        'findings':[{'type':'Domain','label':'example.org','relation':'email domain','sourceUrl':'','citation':'Domain parsed from user input','notes':'Not mailbox verification','externalId':''},
                            {'type':'Domain','label':'mail.example.org','relation':'domain MX server','sourceUrl':'https://dns.google/resolve?name=example.org&type=MX','citation':'DNS MX record','notes':'Domain-level only','externalId':''}]}}
                    return await bridge_fetch(path,opts)
                bridge_state[0]=mock_email
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Contact Intelligence').click()
                await page.locator('#atlasContactValue').fill('research@example.org')
                await page.locator('#atlasContactForm button[type=submit]').click()
                await page.locator('.transformitem').first.wait_for(timeout=8000)
                assert await page.locator('.transformitem').count()==2
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='2'",timeout=8000)
                await page.wait_for_function("document.querySelector('#syncState').textContent.includes('Saved to database')",timeout=8000)
                await page.set_content(page_html,wait_until='load')
                await page.locator('#atlasTokenField').fill(TOKEN)
                await page.locator('#atlasConnect').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='2'",timeout=8000)
                assert await page.locator('#nodeCount').inner_text()=='3'
                # Demonstrate that the Console delegates to the same review system.
                await page.locator('#entityList button').filter(has_text='research@example.org').click()
                await page.locator('.atlas-menu-button').filter(has_text='Tools').click()
                await page.get_by_role('menuitem',name='Command center · Floating').click()
                await page.locator('#opsInput').fill('contact inspect')
                await page.locator('#opsForm button[type=submit]').click()
                await page.locator('#opsOutput').get_by_text('Contact review opened').wait_for(timeout=8000)
                await page.locator('#cancelTransform').click()
                await page.locator('.atlas-console-icon[data-mode="close"]').click()
                async def mock_phone(path,opts):
                    if path=='/api/transforms/contact/phone':
                        return {'status':200,'payload':{
                          'provider':'Phone Intelligence','metadata':{'e164':'+358401234567',
                          'countryCallingCode':358,'numberingRegion':'FI','possible':True,
                          'validNumberingPattern':True,'lineType':'mobile numbering range',
                          'ownerKnown':False,'activeServiceKnown':False},
                          'notice':'Offline metadata only; no subscriber or app usage lookup.',
                          'findings':[{'type':'Place','label':'FI numbering region','relation':'numbering plan region',
                          'sourceUrl':'https://github.com/google/libphonenumber',
                          'citation':'libphonenumber metadata','notes':'Not device location','externalId':''}]}}
                    return await mock_email(path,opts)
                bridge_state[0]=mock_phone
                await page.locator('.atlas-menu-button').filter(has_text='Research').click()
                await page.get_by_role('menuitem',name='Contact Intelligence').click()
                await page.locator('#atlasContactKind').select_option('Phone')
                await page.locator('#atlasContactValue').fill('+358401234567')
                await page.locator('#atlasContactForm button[type=submit]').click()
                await page.locator('.transformitem').first.wait_for(timeout=8000)
                assert await page.locator('.transformitem').count()==1
                await page.locator('#commitTransform').click()
                await page.wait_for_function("document.querySelector('#edgeCount').textContent==='3'",timeout=8000)
                await page.wait_for_function("document.querySelector('#syncState').textContent.startsWith('Saved to database')",timeout=8000)
                assert await page.locator('#nodeCount').inner_text()=='5'
                page.on('dialog',lambda dialog:asyncio.create_task(dialog.accept()))
                await page.locator('#atlasLayout').select_option('radial')
                await page.get_by_role('button', name='Fit graph', exact=True).click()
                await page.wait_for_function("document.querySelector('#syncState').textContent.startsWith('Saved to database')",timeout=8000)
                await page.wait_for_timeout(2200)
                await page.screenshot(path=str(Path(str(screenshot_target('atlas_contact_v013_preview.png')))),full_page=True)
                assert not errors,errors
                await browser.close()
        finally:
            server.terminate()
            try:server.wait(timeout=4)
            except subprocess.TimeoutExpired:server.kill();server.wait()
    print('PASS: Email and Phone graph imports, DB persistence, console command; no page errors')

if __name__=='__main__':asyncio.run(main())
