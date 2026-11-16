"""Disposable Chromium owner provisioning → per-case viewer login smoke test."""
import asyncio
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.admin_security import password_hash

OWNER_PASSWORD = 'disposable-browser-owner-secret-12345'
VIEWER_PASSWORD = 'disposable-browser-viewer-secret-12345'


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


async def run():
    with tempfile.TemporaryDirectory() as temp:
        chosen = port()
        env = {**os.environ, 'DATABASE_URL':f'sqlite:///{temp}/accounts.db',
               'ATLAS_API_TOKEN':'disposable-browser-legacy-token-12345',
               'ATLAS_REQUIRE_TOKEN':'1', 'ATLAS_ADMIN_ENABLED':'1',
               'ATLAS_ADMIN_PASSWORD_HASH':password_hash(OWNER_PASSWORD),
               'ATLAS_ACCESS_MODE':'users','ATLAS_MONITORING_ENABLED':'0','ATLAS_AI_PROVIDER':'off'}
        migration = subprocess.run([sys.executable,'-m','alembic','upgrade','head'],
                                   cwd=ROOT,env=env,capture_output=True,text=True,timeout=45)
        assert migration.returncode == 0, migration.stderr
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from app.models import Project
        engine = create_engine(env['DATABASE_URL'])
        first = '11111111-1111-4111-a111-111111111111'
        hidden = '22222222-2222-4222-a222-222222222222'
        with sessionmaker(bind=engine)() as db:
            db.add(Project(id=first, title='Visible investigation', version=1))
            db.add(Project(id=hidden, title='Restricted investigation', version=1))
            db.commit()
        engine.dispose()
        server = subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app',
                                   '--host','127.0.0.1','--port',str(chosen)],
                                  cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            base=f'http://127.0.0.1:{chosen}'
            for _ in range(100):
                try:
                    with urlopen(base+'/api/health',timeout=.5) as response:
                        if response.status==200:break
                except Exception:await asyncio.sleep(.1)
            else:raise AssertionError('Disposable Atlas server did not start')
            jar=CookieJar()
            opener=build_opener(HTTPCookieProcessor(jar))

            async def bridge(path, options):
                def sync():
                    method=options.get('method','GET')
                    body=options.get('body')
                    headers=dict(options.get('headers') or {})
                    if method in {'POST','PUT','DELETE','PATCH'}:headers['Origin']=base
                    req=Request(base+path,data=body.encode() if body else None,
                                headers=headers,method=method)
                    try:
                        with opener.open(req,timeout=12) as response:
                            return {'status':response.status, 'payload':json.loads(response.read())}
                    except HTTPError as error:
                        return {'status':error.code, 'payload':json.loads(error.read())}
                return await asyncio.to_thread(sync)

            async with async_playwright() as playwright:
                chromium=os.getenv('ATLAS_TEST_CHROMIUM') or (shutil.which('chromium') if sys.platform.startswith('linux') else None)
                browser=await playwright.chromium.launch(headless=True,args=['--no-sandbox'],
                    **({'executable_path':chromium} if chromium else {}))
                try:
                    page=await browser.new_page(viewport={'width':1250,'height':900})
                    page.set_default_timeout(15000)
                    errors=[]
                    page.on('pageerror', lambda error:errors.append(str(error)))
                    await page.expose_function('bridgeAtlas',bridge)
                    js_shim='''window.fetch=async(path,opts={})=>{const r=await window.bridgeAtlas(path,opts);
return {ok:r.status<400,status:r.status,json:async()=>r.payload};};'''
                    admin_html=(ROOT/'app/static/admin.html').read_text().replace('<script defer src="/admin/app.js"></script>','').replace('<link rel="stylesheet" href="/admin/app.css">','')
                    await page.set_content(admin_html)
                    await page.add_script_tag(content=js_shim)
                    await page.add_script_tag(content=(ROOT/'app/static/admin.js').read_text())
                    await page.get_by_label('Owner password').fill(OWNER_PASSWORD)
                    await page.get_by_role('button',name='Sign in').click()
                    await page.get_by_role('heading',name='Individual accounts and investigation access').wait_for()
                    await page.get_by_label('Username').fill('viewer01')
                    await page.get_by_label('Temporary password (16+ characters)').fill(VIEWER_PASSWORD)
                    await page.get_by_label('Account role').select_option('viewer')
                    await page.get_by_role('button',name='Create user').click()
                    await page.get_by_text('viewer01 · viewer · enabled').wait_for()
                    await page.get_by_label('Choose investigation for viewer01').select_option(first)
                    await page.get_by_role('button',name='Grant access').click()
                    await page.get_by_role('button',name='Revoke Visible investigation (viewer)').wait_for()
                    await page.get_by_role('button',name='End owner session').click()
                    await page.get_by_role('heading',name='Owner sign-in').wait_for()
                    viewer_responses = []
                    viewer_paths = {base + suffix for suffix in (
                        '/api/access/login', '/api/access/mode',
                        '/api/access/session', '/api/projects',
                        '/api/projects/' + first,
                    )}

                    def record_viewer_response(response):
                        if response.url in viewer_paths:
                            viewer_responses.append((response.url.removeprefix(base), response.status))

                    page.on('response', record_viewer_response)
                    # Exercise the standalone sign-in page and its real session cookie.
                    await page.goto(base + '/')
                    await page.wait_for_url(base + '/login')
                    await page.get_by_label('Username', exact=True).fill('viewer01')
                    await page.locator('#password').fill(VIEWER_PASSWORD)
                    await page.locator('#submit-login').click()
                    await page.wait_for_url(base + '/')
                    try:
                        await page.get_by_text('Read-only investigation · viewer01').wait_for(timeout=20000)
                    except Exception as error:
                        status = await page.locator('#syncState').all_text_contents()
                        raise AssertionError(
                            f'Viewer workspace did not become ready. URL={page.url}; '
                            f'API statuses={viewer_responses}; sync status={status}; '
                            f'JavaScript errors={errors}'
                        ) from error
                    account = page.get_by_role('button', name='Account · viewer01', exact=True)
                    await account.click()
                    await page.get_by_role('menuitem', name='Account security / MFA').wait_for()
                    await page.get_by_role('menuitem', name='Sign out').wait_for()
                    await page.keyboard.press('Escape')
                    assert await account.evaluate("el => el === document.activeElement")
                    options=await page.locator('#serverProjects option').all_text_contents()
                    assert options==['Visible investigation'],options
                    assert await page.locator('#addEntity').is_disabled()
                    inaccessible=await page.evaluate('''async(id)=>{
                      const r=await fetch('/api/projects/'+id);return r.status; }''',hidden)
                    assert inaccessible==404,inaccessible
                    assert not errors, errors
                finally:
                    await browser.close()
        finally:
            server.terminate()
            try:server.wait(timeout=8)
            except subprocess.TimeoutExpired:
                server.kill();server.wait(timeout=5)
    print('PASS: owner creates and grants account; viewer sees only assigned case and cannot edit')


if __name__=='__main__':
    asyncio.run(run())
