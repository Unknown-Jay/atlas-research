"""Owner portal browser smoke using an isolated Atlas database and cookie-preserving bridge.

No live provider calls, no production credentials, no persistent graph modifications.
"""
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
from app.version import VERSION
PASSWORD = 'only-the-disposable-portal-test-password-987654'
TOKEN = 'only-the-disposable-api-test-token-123456789'


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


async def run():
    with tempfile.TemporaryDirectory() as temp:
        chosen_port = port()
        env = {**os.environ,
               'DATABASE_URL': f'sqlite:///{temp}/admin.db',
               'ATLAS_API_TOKEN': TOKEN, 'ATLAS_REQUIRE_TOKEN': '1',
               'ATLAS_ADMIN_ENABLED': '1',
               'ATLAS_ADMIN_PASSWORD_HASH': password_hash(PASSWORD),
               'ATLAS_MONITORING_ENABLED': '0', 'ATLAS_AI_PROVIDER': 'off'}
        result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                                cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
        assert result.returncode == 0, result.stderr
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(chosen_port)],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        try:
            base = f'http://127.0.0.1:{chosen_port}'
            for _ in range(100):
                try:
                    with urlopen(base + '/api/health', timeout=.5) as response:
                        if response.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(.1)
            else:
                raise AssertionError('Disposable Atlas server did not start')
            cookies = CookieJar()
            opener = build_opener(HTTPCookieProcessor(cookies))
            async with async_playwright() as playwright:
                chromium = os.getenv('ATLAS_TEST_CHROMIUM') or (
                    shutil.which('chromium') if sys.platform.startswith('linux') else None)
                browser = await playwright.chromium.launch(headless=True,
                    args=['--no-sandbox'], **({'executable_path': chromium} if chromium else {}))
                try:
                    page = await browser.new_page(viewport={'width': 1300, 'height': 900})
                    page.set_default_timeout(15000)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))

                    async def bridge(path, options):
                        def sync():
                            body = options.get('body')
                            headers = dict(options.get('headers') or {})
                            if options.get('method') == 'POST':
                                headers['Origin'] = base
                            req = Request(base + path, data=body.encode() if body else None,
                                          headers=headers, method=options.get('method', 'GET'))
                            try:
                                with opener.open(req, timeout=10) as reply:
                                    return {'status': reply.status, 'payload': json.loads(reply.read())}
                            except HTTPError as error:
                                return {'status': error.code, 'payload': json.loads(error.read())}
                        return await asyncio.to_thread(sync)

                    await page.expose_function('bridgeAdmin', bridge)
                    html = (ROOT / 'app/static/admin.html').read_text()
                    # Render original UI but route HTTP via Python, since browser
                    # network access can be restricted in sandboxes/CI hosts.
                    html = html.replace('<script defer src="/admin/app.js"></script>', '')
                    html = html.replace('<link rel="stylesheet" href="/admin/app.css">', '')
                    await page.set_content(html)
                    await page.add_style_tag(content=(ROOT / 'app/static/admin.css').read_text())
                    await page.add_script_tag(content='''
window.fetch = async (path, opts={}) => {
 const result = await window.bridgeAdmin(path, opts);
 return {ok:result.status<400,status:result.status,json:async()=>result.payload};
};''')
                    await page.add_script_tag(content=(ROOT / 'app/static/admin.js').read_text())
                    await page.get_by_role('heading', name='Owner sign-in').wait_for()
                    await page.get_by_label('Owner password').fill(PASSWORD)
                    await page.get_by_role('button', name='Sign in').click()
                    await page.get_by_role('heading', name='Deployment overview').wait_for()
                    # The dashboard is shown before asynchronous status, session,
                    # and audit requests finish; wait for their content, not just
                    # for the heading to become visible.
                    await page.locator('#statusGrid').get_by_text(VERSION, exact=True).wait_for()
                    assert 'Separate password & session' in await page.locator('#statusGrid').inner_text()
                    await page.locator('#sessionList .item').first.wait_for()
                    assert await page.locator('#sessionList .item').count() == 1
                    await page.locator('#auditList').get_by_text('owner_login', exact=True).wait_for()
                    await page.get_by_role('button', name='End owner session').click()
                    await page.get_by_role('heading', name='Owner sign-in').wait_for()
                    assert not errors, errors
                finally:
                    await browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=8)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
    print('PASS: owner portal login, status, audit, session management and logout')


if __name__ == '__main__':
    asyncio.run(run())
