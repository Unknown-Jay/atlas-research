"""Opt-in MFA owner portal Chromium smoke; disposable database, no external calls.

Page assets are rendered locally; fetch is bridged through FastAPI TestClient to
avoid dependence on a sandbox's browser-to-localhost networking policy.
"""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from playwright.async_api import async_playwright

from app.admin_security import _FAILED, password_hash
from app.database import Base, get_db
from app.main import app
from app.mfa import totp

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = 'disposable-owner-mfa-browser-password-1234'
TOKEN = 'disposable-api-token-browser-mfa-123456'


async def run():
    with tempfile.TemporaryDirectory() as temp:
        os.environ['ATLAS_ADMIN_ENABLED'] = '1'
        os.environ['ATLAS_REQUIRE_TOKEN'] = '1'
        os.environ['ATLAS_ADMIN_PASSWORD_HASH'] = password_hash(PASSWORD)
        os.environ['ATLAS_API_TOKEN'] = TOKEN
        os.environ['ATLAS_ACCESS_MODE'] = 'legacy'
        os.environ['ATLAS_MFA_ENCRYPTION_KEY'] = Fernet.generate_key().decode()
        _FAILED.clear()
        engine=create_engine(f'sqlite:///{temp}/mfa.db', connect_args={'check_same_thread':False})
        Base.metadata.create_all(engine)
        factory=sessionmaker(bind=engine,expire_on_commit=False)
        def db_override():
            with factory() as db:
                yield db
        app.dependency_overrides[get_db]=db_override
        try:
            with TestClient(app,base_url='http://127.0.0.1:8000') as client:
                async def bridge(path, options):
                    def call():
                        headers=dict(options.get('headers') or {})
                        headers['Origin']='http://127.0.0.1:8000' if options.get('method') else headers.get('Origin','http://127.0.0.1:8000')
                        body=options.get('body')
                        response=client.request(options.get('method','GET'),path,headers=headers,
                            json=json.loads(body) if body else None)
                        return {'status':response.status_code,'data':response.json()}
                    return await asyncio.to_thread(call)
                async with async_playwright() as playwright:
                    from browser_runtime import chromium_launch_kwargs
                    browser=await playwright.chromium.launch(**chromium_launch_kwargs())
                    try:
                        page=await browser.new_page(viewport={'width':1250,'height':930})
                        page.set_default_timeout(12000)
                        errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
                        await page.expose_function('bridgeMfa',bridge)
                        html=(ROOT/'app/static/admin.html').read_text()
                        html=html.replace('<script defer src="/admin/app.js"></script>','').replace(
                            '<link rel="stylesheet" href="/admin/app.css">','')
                        await page.set_content(html)
                        await page.add_style_tag(content=(ROOT/'app/static/admin.css').read_text())
                        await page.add_script_tag(content='''
window.fetch=async(path,opts={})=>{const r=await window.bridgeMfa(path,opts);
return {ok:r.status<400,status:r.status,json:async()=>r.data};};''')
                        await page.add_script_tag(content=(ROOT/'app/static/admin.js').read_text())
                        await page.locator('#ownerPassword').fill(PASSWORD)
                        await page.get_by_role('button',name='Sign in').click()
                        await page.locator('#dashboard').wait_for(state='visible')
                        await page.locator('#ownerMfaEnroll').click()
                        await page.locator('#ownerMfaSecret').wait_for(state='visible')
                        secret=await page.locator('#ownerMfaSecret').input_value()
                        import time
                        await page.locator('#ownerMfaConfirmCode').fill(totp(secret,int(time.time()//30)))
                        await page.locator('#ownerMfaConfirm').click()
                        await page.locator('#ownerMfaCodesArea').wait_for(state='visible')
                        codes=(await page.locator('#ownerMfaCodes').input_value()).splitlines()
                        assert len(codes)==10
                        await page.locator('#ownerMfaSaved').click()
                        await page.locator('#loginView').wait_for(state='visible')
                        await page.locator('#ownerPassword').fill(PASSWORD)
                        await page.get_by_role('button',name='Sign in').click()
                        await page.get_by_text('Invalid owner credentials or authenticator code').wait_for()
                        await page.locator('#ownerPassword').fill(PASSWORD)
                        await page.locator('#ownerMfaCode').fill(codes[0])
                        await page.get_by_role('button',name='Sign in').click()
                        await page.locator('#dashboard').wait_for(state='visible')
                        await page.get_by_text('Owner MFA',exact=True).wait_for()
                        assert not errors, errors
                        print('PASS: owner MFA enrollment, recovery codes, password-only denial, and Security Center browser UI')
                    finally:
                        await browser.close()
        finally:
            app.dependency_overrides.clear()
            _FAILED.clear()
            engine.dispose()


if __name__=='__main__':
    asyncio.run(run())
